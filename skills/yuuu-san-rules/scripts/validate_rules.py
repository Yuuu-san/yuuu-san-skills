#!/usr/bin/env python3
"""多代理规则体系确定性校验脚本（纯 Python 3 标准库，零第三方依赖）。

校验 Google Antigravity (.agents/rules)、OpenAI Codex (AGENTS.md)、
Claude Code (CLAUDE.md / .claude/rules)、Cursor (.cursor/rules)、
GitHub Copilot (.github/instructions) 与 docs/rules 的结构、Frontmatter 语法、
类型约束、路径引用、大小预算、孤儿索引及跨文件正文重复。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ANTIGRAVITY_DIRS = (".agents/rules", ".agent/rules", "_agents/rules", "_agent/rules")
ANTIGRAVITY_TRIGGERS = {"always_on", "model_decision", "glob", "manual"}
ANTIGRAVITY_FILE_MAX_BYTES = 24_000
AGGREGATE_ALWAYS_ON_WARN_BYTES = 40_000

LINES_WARN_BASE = 60
LINES_WARN_DOMAIN = 50
LINES_WARN_STACK = 45
BYTES_WARN_BASE = 6_000

CODEX_MAX_BYTES = 32_768
CODEX_WARN_BYTES = 24_000
CLAUDE_IMPORT_MAX_DEPTH = 4

DEFAULT_IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "dist",
    "build",
    "out",
    ".next",
    ".nuxt",
    "target",
    "vendor",
    "Library",
    "Packages",
    "Temp",
    "Obj",
    "Logs",
    "Intermediate",
    "Saved",
    "Binaries",
    "DerivedDataCache",
    "addons",
    ".godot",
    ".import",
    ".worktrees",
    ".idea",
    ".vscode",
}

BROAD_GLOBS = {"*", "**", "**/*", "*.*", "./*", "./**", "./**/*", "/**"}
DANGEROUS_UNQUOTED_PREFIXES = ("*", "&", "!", "{", "[", "@", "%")

FENCE_RE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
AGY_INCLUDE_RE = re.compile(r"@\[[^\]]*\]\(([^)]+)\)")
CODE_RULE_PATH_RE = re.compile(
    r"`((?:\./)?(?:\.agents/rules|\.agent/rules|_agents/rules|_agent/rules|\.claude/rules|\.cursor/rules|docs/rules)/[^`\s]+)`"
)
AT_IMPORT_TOKEN_RE = re.compile(
    r"(?:^|(?<=[\s(\[\"'，。；：]))@((?:[^\s#\"'`\\]|\\ )+)"
)
PLACEHOLDER_RE = re.compile(
    r"\{\{\s*(?:待填入|TODO)\s*[：:][^\}]*\}\}|<项目名>|<游戏名>"
)
PREFIX_NUM_RE = re.compile(r"^\d{2}-")
NUMBERED_ITEM_RE = re.compile(r"^\d+\.\s+")
PUNCT_STRIP_RE = re.compile(r"[\s\*_`~，。！？、；：（）()【】\[\]\"'“”‘’,.!?;:\-]+")


@dataclass
class Issue:
    severity: str  # "ERROR" | "WARNING"
    file: str
    message: str


def rel_str(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def read_text_safe(
    path: Path, root: Path, issues: list[Issue], check_bom: bool = True
) -> tuple[str, int] | None:
    rel = rel_str(path, root)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        issues.append(Issue("WARNING", rel, f"读取文件失败，已跳过: {exc}"))
        return None

    size_bytes = len(raw)
    if check_bom and raw.startswith(b"\xef\xbb\xbf"):
        issues.append(
            Issue(
                "ERROR",
                rel,
                "文件包含 UTF-8 BOM（\\ufeff），可能导致部分代理误判 Frontmatter；请改为无 BOM UTF-8",
            )
        )
        raw = raw[3:]

    text = raw.decode("utf-8", errors="replace")
    return text, size_bytes


def strip_unquoted_comment(raw: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(raw):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or raw[idx - 1].isspace():
                return raw[:idx].rstrip()
    return raw.rstrip()


def parse_scalar_token(raw: str) -> tuple[Any, str | None]:
    """解析单个 YAML 标量，保留类型区分（bool / str / None）与危险语法错误。"""
    cleaned = strip_unquoted_comment(raw.strip())
    if not cleaned:
        return None, None

    if cleaned[0] in ('"', "'"):
        q = cleaned[0]
        if len(cleaned) < 2 or cleaned[-1] != q:
            return None, f"YAML 字符串引号未闭合: `{cleaned}`"
        return cleaned[1:-1], None

    if cleaned[0] in DANGEROUS_UNQUOTED_PREFIXES:
        return None, f"YAML 值以 `{cleaned[0]}` 开头但未加引号（会触发 YAML 特殊语法错误），请使用引号包裹: `{cleaned}`"

    if ": " in cleaned or cleaned.endswith(":"):
        return None, f"无引号 YAML 值包含 `: ` 或以 `:` 结尾（会被误解析为嵌套映射），请使用引号包裹: `{cleaned}`"

    if cleaned == "true":
        return True, None
    if cleaned == "false":
        return False, None
    if cleaned in ("null", "~"):
        return None, None
    return cleaned, None


def split_inline_yaml_list(inner: str) -> tuple[list[Any] | None, str | None]:
    items: list[Any] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    brace_depth = 0
    escaped = False

    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_double:
            buf.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            continue
        if not in_single and not in_double:
            if ch == "{":
                brace_depth += 1
            elif ch == "}" and brace_depth > 0:
                brace_depth -= 1
            elif ch == "," and brace_depth == 0:
                token = "".join(buf).strip()
                if not token:
                    return None, "YAML 内联列表存在空元素"
                val, err = parse_scalar_token(token)
                if err:
                    return None, err
                items.append(val)
                buf = []
                continue
        buf.append(ch)

    if in_single or in_double:
        return None, "YAML 内联列表存在未闭合引号"

    tail = "".join(buf).strip()
    if tail:
        val, err = parse_scalar_token(tail)
        if err:
            return None, err
        items.append(val)
    return items, None


def parse_frontmatter(text: str) -> tuple[bool, dict[str, Any] | None, str | None]:
    """解析 YAML Frontmatter（纯标准库，拦截常见真实 YAML 静默失效写法）。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return False, None, None

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break

    if end_idx is None:
        return True, None, "Frontmatter 缺少闭合标记 `---`"

    fm_lines = lines[1:end_idx]
    if not any(ln.strip() and not ln.strip().startswith("#") for ln in fm_lines):
        return True, {}, None

    data: dict[str, Any] = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if "\t" in line[: len(line) - len(line.lstrip())]:
            return True, None, f"Frontmatter 第 {i + 2} 行存在制表符缩进，YAML 解析将失败"
        if ":" not in line or line.startswith(" "):
            return True, None, f"Frontmatter 第 {i + 2} 行格式无效: {stripped}"

        key, rest = line.split(":", 1)
        key = key.strip()
        if not key:
            return True, None, f"Frontmatter 第 {i + 2} 行键名为空"
        if key in data:
            return True, None, f"Frontmatter 存在重复键 `{key}`"

        rest_no_comment = strip_unquoted_comment(rest.strip())

        # 多行块标量（> / >- / >+ / | / |- / |+）
        if rest_no_comment in {">", ">-", ">+", "|", "|-", "|+"}:
            collected: list[str] = []
            i += 1
            while i < len(fm_lines):
                sub = fm_lines[i]
                if not sub.strip():
                    collected.append("")
                    i += 1
                    continue
                if sub.startswith("\t"):
                    return True, None, f"Frontmatter 第 {i + 2} 行块标量含制表符缩进"
                if sub.startswith(" "):
                    collected.append(sub.strip())
                    i += 1
                    continue
                break
            data[key] = " ".join(part for part in collected if part).strip()
            continue

        # 空值后跟 YAML 列表项（支持合法 0 缩进或空格缩进）
        if rest_no_comment == "":
            items: list[Any] = []
            j = i + 1
            saw_list = False
            while j < len(fm_lines):
                sub = fm_lines[j]
                sub_s = sub.strip()
                if not sub_s or sub_s.startswith("#"):
                    j += 1
                    continue
                if sub.startswith("\t"):
                    return True, None, f"Frontmatter 第 {j + 2} 行列表含制表符缩进"
                if sub_s.startswith("- ") or sub_s == "-":
                    saw_list = True
                    item_raw = sub_s[2:].strip() if len(sub_s) > 1 else ""
                    if not item_raw:
                        return True, None, f"Frontmatter 字段 `{key}` 存在空列表项"
                    val, err = parse_scalar_token(item_raw)
                    if err:
                        return True, None, err
                    items.append(val)
                    j += 1
                    continue
                if not sub.startswith(" "):
                    break
                return True, None, f"Frontmatter 字段 `{key}` 下的缩进内容语法无效: {sub_s}"
            data[key] = items if saw_list else None
            i = j
            continue

        # 内联列表 [...]
        if rest_no_comment.startswith("["):
            if not rest_no_comment.endswith("]"):
                return True, None, f"Frontmatter 字段 `{key}` 的内联列表缺少闭合 `]`"
            inner = rest_no_comment[1:-1].strip()
            if not inner:
                data[key] = []
            else:
                parsed_list, err = split_inline_yaml_list(inner)
                if err or parsed_list is None:
                    return True, None, err or "内联列表解析失败"
                data[key] = parsed_list
            i += 1
            continue

        val, err = parse_scalar_token(rest)
        if err:
            return True, None, err
        data[key] = val
        i += 1

    return True, data, None


def strip_fenced_code_blocks(text: str) -> list[str]:
    result: list[str] = []
    in_fence = False
    fence_marker = ""
    for line in text.splitlines():
        m = FENCE_RE.match(line)
        if m:
            marker = m.group(1)
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif marker == fence_marker:
                in_fence = False
                fence_marker = ""
            continue
        if not in_fence:
            result.append(line)
    return result


def strip_fences_and_inline_code(text: str) -> list[str]:
    return [INLINE_CODE_RE.sub("", ln) for ln in strip_fenced_code_blocks(text)]


def count_non_empty_lines(text: str) -> int:
    return sum(1 for ln in text.splitlines() if ln.strip())


def is_ignorable_target(raw_target: str) -> bool:
    target = raw_target.strip().strip("<>")
    if not target:
        return True
    lower = target.lower()
    if lower.startswith(("http://", "https://", "mailto:", "file://", "conversation://", "#")):
        return True
    if any(ch in target for ch in ("*", "?", "<", ">", "{", "}")):
        return True
    return False


def clean_md_link_target(raw: str) -> str:
    """剥离 Markdown 链接末尾可选的 `"title"` 或 `'title'`。"""
    s = raw.strip()
    if s.startswith("<") and ">" in s:
        return s[1 : s.index(">")].strip()
    m = re.match(r'^(\S+)\s+(?:"[^"]*"|\'[^\']*\')\s*$', s)
    if m:
        return m.group(1)
    return s


def resolve_relative_checked(
    source_file: Path,
    project_root: Path,
    raw_target: str,
    issues: list[Issue],
    rel_source: str,
    label: str,
) -> Path | None:
    if "\\" in raw_target:
        issues.append(
            Issue("WARNING", rel_source, f"{label} `{raw_target}` 含反斜杠 `\\`，在 Linux/macOS 下可能失效，建议改用 `/`")
        )
    clean = raw_target.strip().strip("<>").split("#", 1)[0].split("?", 1)[0].replace("\\ ", " ").strip()
    if not clean:
        return None
    if os.path.isabs(clean):
        issues.append(Issue("ERROR", rel_source, f"{label} `{raw_target}` 使用了绝对路径，跨设备不可移植"))
        return None

    candidate = (source_file.parent / clean).resolve()
    try:
        candidate.relative_to(project_root)
    except ValueError:
        issues.append(Issue("ERROR", rel_source, f"{label} `{raw_target}` 越出项目根目录"))
        return None

    if candidate.exists():
        return candidate

    root_clean = clean[2:] if clean.startswith("./") else clean
    root_candidate = (project_root / root_clean).resolve()
    if root_candidate.exists():
        issues.append(
            Issue(
                "ERROR",
                rel_source,
                f"{label} `{raw_target}` 相对当前文件目录解析失败（仅相对项目根存在），请改写为正确的相对路径",
            )
        )
    else:
        issues.append(Issue("ERROR", rel_source, f"{label}指向不存在的路径: `{raw_target}`"))
    return None


def check_links_and_placeholders(
    path: Path,
    text: str,
    project_root: Path,
    issues: list[Issue],
    allow_at_import: bool = False,
) -> tuple[set[Path], list[str]]:
    """校验 Markdown 链接、反引号规则路径及未替换占位符。返回引用的本地规则路径集合与非空文本行。"""
    rel = rel_str(path, project_root)
    referenced_paths: set[Path] = set()
    lines_no_fence = strip_fenced_code_blocks(text)
    lines_no_code = [INLINE_CODE_RE.sub("", ln) for ln in lines_no_fence]

    # 1. 占位符检测（避开代码块与行内反引号）
    for idx, ln in enumerate(lines_no_code, start=1):
        m = PLACEHOLDER_RE.search(ln)
        if m:
            issues.append(
                Issue("ERROR", rel, f"正文存在未替换的模板占位符 `{m.group(0)}`（空仓未定型项请明确写为 `待定（触发时机）`）")
            )
            break

    # 2. Markdown 相对链接检测（仅扫描非反引号文本）
    seen_md: set[str] = set()
    for ln in lines_no_code:
        # 跳过 Antigravity @[label](path) 的括号部分单独处理
        for m in MD_LINK_RE.finditer(ln):
            raw_t = clean_md_link_target(m.group(1))
            if is_ignorable_target(raw_t) or raw_t in seen_md:
                continue
            seen_md.add(raw_t)
            resolved = resolve_relative_checked(path, project_root, raw_t, issues, rel, "Markdown 链接")
            if resolved:
                referenced_paths.add(resolved)

    # 3. 反引号中的显式规则路径（按项目根解析）
    seen_code_paths: set[str] = set()
    for ln in lines_no_fence:
        for m in CODE_RULE_PATH_RE.finditer(ln):
            raw_t = m.group(1)
            if is_ignorable_target(raw_t) or raw_t in seen_code_paths:
                continue
            seen_code_paths.add(raw_t)
            clean = raw_t[2:] if raw_t.startswith("./") else raw_t
            target = (project_root / clean).resolve()
            if not target.exists():
                issues.append(Issue("ERROR", rel, f"反引号引用的规则路径不存在: `{raw_t}`"))
            else:
                referenced_paths.add(target)

    # 4. Antigravity 文件内未加反引号的 @[label](path) 或普通路径引用的存在性（仅作非 @import 文件检查）
    if not allow_at_import:
        for ln in lines_no_code:
            for m in AGY_INCLUDE_RE.finditer(ln):
                raw_t = clean_md_link_target(m.group(1))
                if not is_ignorable_target(raw_t):
                    resolve_relative_checked(path, project_root, raw_t, issues, rel, "Antigravity 引用")

    return referenced_paths, lines_no_code


def check_broad_globs(patterns: list[str], rel: str, field_name: str, issues: list[Issue]) -> None:
    for pat in patterns:
        cleaned = pat.strip()
        if cleaned in BROAD_GLOBS:
            issues.append(
                Issue(
                    "WARNING",
                    rel,
                    f"`{field_name}` 包含过宽模式 `{cleaned}`，会退化为全仓库生效，请收窄为具体扩展名或子目录",
                )
            )


def normalize_clause(raw: str) -> str:
    s = raw.strip()
    if s.startswith(("- ", "* ")):
        s = s[2:].strip()
    else:
        s = NUMBERED_ITEM_RE.sub("", s).strip()
    return PUNCT_STRIP_RE.sub("", s).lower()


def extract_normalized_clauses(text: str) -> list[str]:
    clauses: list[str] = []
    in_fm = False
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                start = idx + 1
                break
    for ln in strip_fenced_code_blocks("\n".join(lines[start:])):
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith(">") or s.startswith("|"):
            continue
        norm = normalize_clause(s)
        if len(norm) >= 8:
            clauses.append(norm)
    return clauses


def walk_project_files(root: Path, ignored_dirs: set[str], issues: list[Issue]) -> list[Path]:
    files: list[Path] = []

    def on_walk_error(err: OSError) -> None:
        issues.append(Issue("WARNING", rel_str(Path(err.filename or "."), root), f"目录遍历受限: {err}"))

    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False, onerror=on_walk_error):
        dirnames[:] = sorted(d for d in dirnames if d not in ignored_dirs)
        cur = Path(dirpath)
        for fname in sorted(filenames):
            files.append(cur / fname)
    return files


def check_exact_filename_case(path: Path, expected_name: str, root: Path, issues: list[Issue]) -> None:
    try:
        actual_names = os.listdir(path.parent)
    except OSError:
        return
    if expected_name not in actual_names:
        matches = [n for n in actual_names if n.lower() == expected_name.lower()]
        if matches:
            issues.append(
                Issue(
                    "WARNING",
                    rel_str(path, root),
                    f"实际文件名为 `{matches[0]}`（大小写与标准 `{expected_name}` 不符），在 Linux/macOS 下可能无法被识别",
                )
            )


def estimate_antigravity_expanded_bytes(path: Path, text: str, base_bytes: int, root: Path) -> int:
    total = base_bytes
    for ln in strip_fences_and_inline_code(text):
        for m in AGY_INCLUDE_RE.finditer(ln):
            raw_t = clean_md_link_target(m.group(1))
            if is_ignorable_target(raw_t) or os.path.isabs(raw_t):
                continue
            target = (path.parent / raw_t.split("#", 1)[0]).resolve()
            try:
                target.relative_to(root)
                if target.is_file():
                    total += target.stat().st_size
            except (ValueError, OSError):
                continue
    return total


def check_antigravity_rules(
    root: Path, issues: list[Issue]
) -> tuple[list[Path], list[tuple[Path, str]], list[tuple[Path, str]], int]:
    """返回 (checked_files, always_on_rules, demand_rules_10_20, always_on_bytes)。"""
    checked: list[Path] = []
    always_on_rules: list[tuple[Path, str]] = []
    demand_rules: list[tuple[Path, str]] = []
    always_on_bytes = 0
    existing_dirs: list[str] = []

    for folder_name in ANTIGRAVITY_DIRS:
        rules_dir = root / folder_name
        if not rules_dir.is_dir():
            continue
        existing_dirs.append(folder_name)

        top_md: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(rules_dir, topdown=True, followlinks=False):
            dirnames.sort()
            cur = Path(dirpath)
            for fname in sorted(filenames):
                p = cur / fname
                rel = rel_str(p, root)
                if p.suffix.lower() != ".md":
                    checked.append(p)
                    issues.append(
                        Issue("WARNING", rel, f"`{folder_name}/` 内的非 `.md` 文件会被 Antigravity 忽略")
                    )
                    continue

                checked.append(p)
                read_res = read_text_safe(p, root, issues)
                if read_res is None:
                    continue
                text, size_bytes = read_res

                if cur != rules_dir:
                    issues.append(
                        Issue(
                            "ERROR",
                            rel,
                            f"位于嵌套子目录中；Antigravity 仅平铺扫描 `{folder_name}/` 第一层 `.md`，子目录文件会被静默忽略",
                        )
                    )
                else:
                    top_md.append(p)

                check_links_and_placeholders(p, text, root, issues)

                expanded_bytes = estimate_antigravity_expanded_bytes(p, text, size_bytes, root)
                if expanded_bytes > ANTIGRAVITY_FILE_MAX_BYTES:
                    issues.append(
                        Issue(
                            "ERROR",
                            rel,
                            f"展开后大小为 {expanded_bytes} bytes，超过 Antigravity 单文件 {ANTIGRAVITY_FILE_MAX_BYTES} bytes 上限",
                        )
                    )

                has_fm, data, fm_err = parse_frontmatter(text)
                if not has_fm:
                    issues.append(Issue("ERROR", rel, "缺少 YAML Frontmatter（必须声明 `trigger`）"))
                    continue
                if fm_err or data is None:
                    issues.append(Issue("ERROR", rel, fm_err or "Frontmatter 解析失败"))
                    continue

                trigger = data.get("trigger")
                if not isinstance(trigger, str) or trigger not in ANTIGRAVITY_TRIGGERS:
                    issues.append(
                        Issue(
                            "ERROR",
                            rel,
                            f"`trigger` 值为 `{trigger}`，必须严格小写且属于 {sorted(ANTIGRAVITY_TRIGGERS)}",
                        )
                    )
                    continue

                ne_lines = count_non_empty_lines(text)
                if trigger == "always_on":
                    always_on_rules.append((p, text))
                    always_on_bytes += size_bytes
                    if ne_lines > LINES_WARN_BASE or size_bytes > BYTES_WARN_BASE:
                        issues.append(
                            Issue(
                                "WARNING",
                                rel,
                                f"第 0 层 `always_on` 规则偏重（{ne_lines} 非空行 / {size_bytes} bytes，建议 ≤ {LINES_WARN_BASE} 非空行），请将按需细节下沉到 10-/20- 层",
                            )
                        )
                elif trigger == "model_decision":
                    desc = data.get("description")
                    if not isinstance(desc, str) or not desc.strip():
                        issues.append(
                            Issue("ERROR", rel, "`trigger: model_decision` 必须提供非空字符串 `description`")
                        )
                    demand_rules.append((p, trigger))
                    if ne_lines > LINES_WARN_DOMAIN:
                        issues.append(
                            Issue("WARNING", rel, f"`10-` 规则共 {ne_lines} 非空行，建议控制在 {LINES_WARN_DOMAIN} 非空行以内")
                        )
                elif trigger == "glob":
                    globs_val = data.get("globs")
                    glob_val = data.get("glob")
                    used_key = "globs"
                    target_val = globs_val
                    if globs_val is None and glob_val is not None:
                        used_key = "glob"
                        target_val = glob_val
                        issues.append(
                            Issue("WARNING", rel, "建议将单数键名 `glob` 统一为标准键名 `globs`")
                        )

                    if isinstance(target_val, list):
                        issues.append(
                            Issue(
                                "ERROR",
                                rel,
                                f"Antigravity `{used_key}` 必须为带引号的逗号分隔字符串（如 `\"*.gd, **/*.gd\"`），写 YAML 列表会导致解析失效",
                            )
                        )
                    elif not isinstance(target_val, str) or not target_val.strip():
                        issues.append(
                            Issue("ERROR", rel, "`trigger: glob` 必须提供非空字符串 `globs`（如 `\"*.ts, **/*.ts\"`）")
                        )
                    else:
                        patterns = [x.strip() for x in target_val.split(",") if x.strip()]
                        check_broad_globs(patterns, rel, used_key, issues)

                    demand_rules.append((p, trigger))
                    if ne_lines > LINES_WARN_STACK:
                        issues.append(
                            Issue("WARNING", rel, f"`20-` 规则共 {ne_lines} 非空行，建议控制在 {LINES_WARN_STACK} 非空行以内")
                        )

        if len(top_md) >= 2:
            for p in top_md:
                if not PREFIX_NUM_RE.match(p.name):
                    issues.append(
                        Issue(
                            "WARNING",
                            rel_str(p, root),
                            "多规则文件共存时建议使用两位数字前缀编号（如 `00-`、`10-`、`20-`）保持分层可读性",
                        )
                    )

    if len(existing_dirs) > 1:
        issues.append(
            Issue(
                "WARNING",
                existing_dirs[0],
                f"同时存在多个 Antigravity 规则目录 {existing_dirs}，可能导致规则重叠或重复加载",
            )
        )

    return checked, always_on_rules, demand_rules, always_on_bytes


def is_path_like_at_token(token: str) -> bool:
    return (
        "/" in token
        or "\\" in token
        or "." in token
        or token.lower().endswith((".md", ".txt", ".json", ".yaml", ".yml"))
    )


def validate_claude_at_imports(
    doc_path: Path,
    text: str,
    root: Path,
    issues: list[Issue],
    in_scoped_rule: bool = False,
    depth: int = 0,
    stack: tuple[Path, ...] = (),
    visited_global: set[Path] | None = None,
) -> set[Path]:
    """扫描非代码区任意位置的 `@path` 导入，验证存在性、越界、深度、循环与按需泄漏。"""
    if visited_global is None:
        visited_global = set()
    rel = rel_str(doc_path, root)
    imported_files: set[Path] = set()
    lines_no_code = strip_fences_and_inline_code(text)

    for ln in lines_no_code:
        for m in AT_IMPORT_TOKEN_RE.finditer(ln):
            raw_token = m.group(1).rstrip(".,;:!?)]}>'\"，。；：！？）】")
            if not raw_token or not is_path_like_at_token(raw_token):
                continue

            if in_scoped_rule:
                issues.append(
                    Issue(
                        "ERROR",
                        rel,
                        f"带 `paths:` 的 `.claude/rules/` 文件内禁止使用 `@{raw_token}` 导入（会绕过路径作用域全局加载），请改为纯路径阅读提示",
                    )
                )

            resolved = resolve_relative_checked(
                doc_path, root, raw_token, issues, rel, f"`@{raw_token}` 导入"
            )
            if resolved is None:
                continue

            imported_files.add(resolved)
            norm_name = resolved.name.lower()
            if doc_path.name.lower() == "claude.md" and re.match(r"^[1-9]\d-", norm_name):
                issues.append(
                    Issue(
                        "ERROR",
                        rel,
                        f"`CLAUDE.md` 禁止使用 `@{raw_token}` 直接导入 `{resolved.name}`，否则会在会话启动时全量展开破坏按需分层；请改为纯路径指引",
                    )
                )

            if resolved in stack:
                issues.append(Issue("ERROR", rel, f"`@{raw_token}` 构成循环导入"))
                continue
            if depth + 1 > CLAUDE_IMPORT_MAX_DEPTH:
                issues.append(
                    Issue("ERROR", rel, f"`@{raw_token}` 超过 Claude Code 最大 {CLAUDE_IMPORT_MAX_DEPTH} 跳嵌套导入限制")
                )
                continue

            if resolved.is_file() and resolved not in visited_global:
                visited_global.add(resolved)
                sub_res = read_text_safe(resolved, root, issues, check_bom=False)
                if sub_res is not None:
                    sub_text, _ = sub_res
                    # 被 @AGENTS.md 导入的 AGENTS.md 内不应写 Antigravity 专属 @[label](path)
                    for sub_ln in strip_fences_and_inline_code(sub_text):
                        if AGY_INCLUDE_RE.search(sub_ln):
                            issues.append(
                                Issue(
                                    "ERROR",
                                    rel_str(resolved, root),
                                    "被 `CLAUDE.md` 导入的文档内含 Antigravity 专属 `@[label](path)` 语法，请改为标准 Markdown 链接或纯路径",
                                )
                            )
                            break
                    sub_imports = validate_claude_at_imports(
                        resolved,
                        sub_text,
                        root,
                        issues,
                        in_scoped_rule=False,
                        depth=depth + 1,
                        stack=stack + (doc_path,),
                        visited_global=visited_global,
                    )
                    imported_files.update(sub_imports)

    return imported_files


def check_codex_and_entries(
    root: Path,
    all_files: list[Path],
    always_on_rules: list[tuple[Path, str]],
    issues: list[Issue],
) -> tuple[list[Path], set[Path], int]:
    """返回 (checked_files, root_referenced_paths, entry_always_on_bytes)。"""
    checked: list[Path] = []
    root_referenced: set[Path] = set()
    entry_always_on_bytes = 0

    entry_map: dict[Path, str] = {}
    agents_dirs: set[Path] = set()

    for p in all_files:
        low = p.name.lower()
        if low in ("agents.md", "agents.override.md", "claude.md", "gemini.md"):
            expected = {
                "agents.md": "AGENTS.md",
                "agents.override.md": "AGENTS.override.md",
                "claude.md": "CLAUDE.md",
                "gemini.md": "GEMINI.md",
            }[low]
            check_exact_filename_case(p, expected, root, issues)
            entry_map[p] = expected
            checked.append(p)
            if low in ("agents.md", "agents.override.md"):
                agents_dirs.add(p.parent)

    # 1. Codex 目录链字节预算（跳过纯空白 AGENTS.override.md）
    for target_dir in sorted(agents_dirs):
        rel_parts = target_dir.relative_to(root).parts
        chain = [root]
        cur = root
        for part in rel_parts:
            cur = cur / part
            chain.append(cur)

        total_bytes = 0
        included: list[str] = []
        for d in chain:
            chosen = None
            for cname in ("AGENTS.override.md", "AGENTS.md"):
                cand = d / cname
                if cand.is_file():
                    res = read_text_safe(cand, root, issues, check_bom=False)
                    if res is not None:
                        t, b = res
                        if cname == "AGENTS.override.md" and not t.strip():
                            continue  # Codex 跳过空 override 回退到 AGENTS.md
                        chosen = (cand, b)
                        break
            if chosen is not None:
                total_bytes += chosen[1]
                included.append(rel_str(chosen[0], root))

        leaf_label = included[-1] if included else rel_str(target_dir, root)
        if total_bytes > CODEX_MAX_BYTES:
            issues.append(
                Issue(
                    "ERROR",
                    leaf_label,
                    f"沿路径合并 AGENTS 文档总大小为 {total_bytes} bytes（含 {' -> '.join(included)}），超过 Codex 默认 {CODEX_MAX_BYTES} bytes 上限（注：该上限还需扣除全局 ~/.codex/AGENTS.md 占用）",
                )
            )
        elif total_bytes > CODEX_WARN_BYTES:
            issues.append(
                Issue(
                    "WARNING",
                    leaf_label,
                    f"沿路径合并 AGENTS 文档总大小为 {total_bytes} bytes（不含全局 ~/.codex/AGENTS.md 占用），接近 Codex 32 KiB 上限，建议压缩",
                )
            )

    # 2. 入口文件链接、占位符、CLAUDE @import 与体积
    root_agents_path = (root / "AGENTS.md").resolve()
    root_claude_path = (root / "CLAUDE.md").resolve()

    for doc_path, expected_name in sorted(entry_map.items()):
        read_res = read_text_safe(doc_path, root, issues)
        if read_res is None:
            continue
        text, size_bytes = read_res
        rel = rel_str(doc_path, root)

        if expected_name == "GEMINI.md":
            entry_always_on_bytes += size_bytes
            if size_bytes > ANTIGRAVITY_FILE_MAX_BYTES:
                issues.append(
                    Issue("ERROR", rel, f"GEMINI.md 大小为 {size_bytes} bytes，超过 {ANTIGRAVITY_FILE_MAX_BYTES} bytes 上限")
                )
        elif expected_name in ("AGENTS.md", "AGENTS.override.md"):
            entry_always_on_bytes += size_bytes

        refs, _ = check_links_and_placeholders(doc_path, text, root, issues, allow_at_import=(expected_name == "CLAUDE.md"))
        if doc_path.resolve() in (root_agents_path, root_claude_path):
            root_referenced.update(refs)

        if expected_name == "CLAUDE.md":
            imported = validate_claude_at_imports(
                doc_path,
                text,
                root,
                issues,
                in_scoped_rule=False,
                depth=0,
                stack=(),
            )
            if doc_path.resolve() == root_claude_path:
                root_referenced.update(imported)
                # 沿 @AGENTS.md 展开一跳已链接引用用于孤儿检查
                for imp in list(imported):
                    if imp.is_file():
                        sub = read_text_safe(imp, root, issues, check_bom=False)
                        if sub is not None:
                            sub_refs, _ = check_links_and_placeholders(imp, sub[0], root, [], allow_at_import=False)
                            root_referenced.update(sub_refs)

    # 3. 蓝图 A1 根 AGENTS.md 第 0 层行数预警（仅在无 always_on .agents/rules 时）
    root_agents = root / "AGENTS.md"
    if root_agents.is_file():
        res = read_text_safe(root_agents, root, issues, check_bom=False)
        if res is not None:
            agents_text, agents_bytes = res
            if not always_on_rules:
                ne_lines = count_non_empty_lines(agents_text)
                if ne_lines > LINES_WARN_BASE or agents_bytes > BYTES_WARN_BASE:
                    issues.append(
                        Issue(
                            "WARNING",
                            "AGENTS.md",
                            f"第 0 层根 `AGENTS.md` 偏重（{ne_lines} 非空行 / {agents_bytes} bytes，建议 ≤ {LINES_WARN_BASE} 非空行），请将专项细节下沉到 `.agents/rules/10-`/`20-`",
                        )
                    )
            else:
                # A2 防正文重复检测（任意 trigger: always_on 规则文件 vs 根 AGENTS.md）
                agents_clauses = set(extract_normalized_clauses(agents_text))
                if agents_clauses:
                    for base_path, base_text in always_on_rules:
                        base_clauses = extract_normalized_clauses(base_text)
                        if not base_clauses:
                            continue
                        dup_count = sum(1 for c in base_clauses if c in agents_clauses)
                        ratio = dup_count / len(base_clauses)
                        if dup_count >= 3 and ratio >= 0.35:
                            issues.append(
                                Issue(
                                    "ERROR",
                                    "AGENTS.md",
                                    f"根 `AGENTS.md` 与常驻规则 `{rel_str(base_path, root)}` 存在 {dup_count}/{len(base_clauses)} 条正文重复，会导致 Antigravity 双重加载；请删去重复正文，仅保留薄条件索引或采用蓝图 A1",
                                )
                            )

    return checked, root_referenced, entry_always_on_bytes


def check_claude_rules(root: Path, issues: list[Issue]) -> list[Path]:
    checked: list[Path] = []
    claude_dir = root / ".claude/rules"
    if not claude_dir.is_dir():
        return checked

    for dirpath, dirnames, filenames in os.walk(claude_dir, topdown=True, followlinks=False):
        dirnames.sort()
        cur = Path(dirpath)
        for fname in sorted(filenames):
            if not fname.lower().endswith(".md"):
                continue
            p = cur / fname
            checked.append(p)
            rel = rel_str(p, root)
            res = read_text_safe(p, root, issues)
            if res is None:
                continue
            text, _ = res

            check_links_and_placeholders(p, text, root, issues)

            has_fm, data, fm_err = parse_frontmatter(text)
            is_scoped = False
            if has_fm:
                if fm_err or data is None:
                    issues.append(
                        Issue(
                            "ERROR",
                            rel,
                            f"{fm_err or 'YAML Frontmatter 解析失败'}；Claude Code 会静默忽略无效 Frontmatter 并退化为全局常驻加载",
                        )
                    )
                elif "paths" in data:
                    paths_val = data.get("paths")
                    if isinstance(paths_val, str):
                        issues.append(
                            Issue(
                                "ERROR",
                                rel,
                                "Claude Code `paths` 必须为带引号的 YAML 字符串列表（`paths:\\n  - \"src/**/*.ts\"`），写单个字符串会失效",
                            )
                        )
                    elif not isinstance(paths_val, list) or not any(isinstance(x, str) and x.strip() for x in paths_val):
                        issues.append(
                            Issue("ERROR", rel, "`paths` 字段为空；请填入至少一个带引号的有效 glob 列表或移除 `paths` 字段")
                        )
                    else:
                        is_scoped = True
                        check_broad_globs([str(x) for x in paths_val], rel, "paths", issues)

            validate_claude_at_imports(p, text, root, issues, in_scoped_rule=is_scoped, depth=0, stack=())

    return checked


def check_cursor_rules(root: Path, issues: list[Issue]) -> list[Path]:
    checked: list[Path] = []
    cursor_dir = root / ".cursor/rules"
    if not cursor_dir.is_dir():
        return checked

    for dirpath, dirnames, filenames in os.walk(cursor_dir, topdown=True, followlinks=False):
        dirnames.sort()
        cur = Path(dirpath)
        for fname in sorted(filenames):
            p = cur / fname
            rel = rel_str(p, root)
            low_suf = p.suffix.lower()
            if low_suf == ".md":
                checked.append(p)
                issues.append(
                    Issue("ERROR", rel, "Cursor `.cursor/rules/` 会忽略 `.md` 文件，必须使用 `.mdc` 后缀")
                )
                continue
            if low_suf != ".mdc":
                continue

            checked.append(p)
            res = read_text_safe(p, root, issues)
            if res is None:
                continue
            text, _ = res
            check_links_and_placeholders(p, text, root, issues)

            has_fm, data, fm_err = parse_frontmatter(text)
            if not has_fm or fm_err or data is None:
                issues.append(Issue("ERROR", rel, fm_err or "`.mdc` 文件缺少有效的 YAML Frontmatter 标记 `---`"))
                continue

            if "alwaysApply" in data:
                aa = data.get("alwaysApply")
                if not isinstance(aa, bool):
                    issues.append(
                        Issue(
                            "ERROR",
                            rel,
                            f"`.mdc` 的 `alwaysApply` 值为 `{aa}`，必须为严格小写 YAML 布尔值 `true` 或 `false`",
                        )
                    )

            globs_val = data.get("globs")
            if isinstance(globs_val, list):
                check_broad_globs([str(x) for x in globs_val], rel, "globs", issues)
            elif isinstance(globs_val, str) and globs_val.strip():
                check_broad_globs([x.strip() for x in globs_val.split(",") if x.strip()], rel, "globs", issues)

    return checked


def check_copilot_and_docs_rules(root: Path, issues: list[Issue]) -> list[Path]:
    checked: list[Path] = []

    copilot_main = root / ".github/copilot-instructions.md"
    if copilot_main.is_file():
        checked.append(copilot_main)
        res = read_text_safe(copilot_main, root, issues)
        if res is not None:
            check_links_and_placeholders(copilot_main, res[0], root, issues)

    instr_dir = root / ".github/instructions"
    if instr_dir.is_dir():
        for dirpath, dirnames, filenames in os.walk(instr_dir, topdown=True, followlinks=False):
            dirnames.sort()
            cur = Path(dirpath)
            for fname in sorted(filenames):
                if not fname.endswith(".instructions.md"):
                    continue
                p = cur / fname
                checked.append(p)
                rel = rel_str(p, root)
                res = read_text_safe(p, root, issues)
                if res is None:
                    continue
                text, _ = res
                check_links_and_placeholders(p, text, root, issues)
                has_fm, data, fm_err = parse_frontmatter(text)
                if not has_fm or fm_err or data is None:
                    issues.append(Issue("ERROR", rel, fm_err or "Copilot `.instructions.md` 缺少有效 Frontmatter"))
                else:
                    apply_to = data.get("applyTo")
                    if isinstance(apply_to, list):
                        check_broad_globs([str(x) for x in apply_to], rel, "applyTo", issues)
                    elif not isinstance(apply_to, str) or not apply_to.strip():
                        issues.append(Issue("ERROR", rel, "Copilot `.instructions.md` 必须提供非空 `applyTo`"))
                    else:
                        check_broad_globs([x.strip() for x in apply_to.split(",") if x.strip()], rel, "applyTo", issues)

    docs_rules = root / "docs/rules"
    if docs_rules.is_dir():
        for dirpath, dirnames, filenames in os.walk(docs_rules, topdown=True, followlinks=False):
            dirnames.sort()
            cur = Path(dirpath)
            for fname in sorted(filenames):
                if not fname.lower().endswith(".md"):
                    continue
                p = cur / fname
                checked.append(p)
                res = read_text_safe(p, root, issues)
                if res is None:
                    continue
                if not res[0].strip():
                    issues.append(Issue("WARNING", rel_str(p, root), "规则文件为空"))
                else:
                    check_links_and_placeholders(p, res[0], root, issues)

    return checked


def validate_project(project_root: Path, extra_excludes: list[str] | None = None) -> tuple[list[Issue], dict[str, int]]:
    issues: list[Issue] = []
    if not project_root.is_dir():
        issues.append(Issue("ERROR", str(project_root), "指定项目目录不存在"))
        return issues, {"checked_files": 0, "errors": 1, "warnings": 0}

    ignored = set(DEFAULT_IGNORED_DIRS)
    if extra_excludes:
        ignored.update(extra_excludes)

    all_files = walk_project_files(project_root, ignored, issues)
    checked: list[Path] = []

    ag_checked, always_on_rules, demand_rules, ag_always_on_bytes = check_antigravity_rules(project_root, issues)
    checked.extend(ag_checked)

    entry_checked, root_referenced, entry_always_on_bytes = check_codex_and_entries(
        project_root, all_files, always_on_rules, issues
    )
    checked.extend(entry_checked)

    checked.extend(check_claude_rules(project_root, issues))
    checked.extend(check_cursor_rules(project_root, issues))
    checked.extend(check_copilot_and_docs_rules(project_root, issues))

    # 聚合常驻规则体积预警
    total_always_on_bytes = ag_always_on_bytes + entry_always_on_bytes
    if total_always_on_bytes > AGGREGATE_ALWAYS_ON_WARN_BYTES:
        issues.append(
            Issue(
                "WARNING",
                ".",
                f"常驻规则聚合大小为 {total_always_on_bytes} bytes（偏高），请精简第 0 层并将细节下沉到 10-/20- 层",
            )
        )

    # 孤儿按需规则检测（仅当根存在 AGENTS.md 或 CLAUDE.md 时触发）
    has_root_entry = (project_root / "AGENTS.md").is_file() or (project_root / "CLAUDE.md").is_file()
    if has_root_entry and demand_rules:
        resolved_refs = {p.resolve() for p in root_referenced}
        for rule_path, trigger in demand_rules:
            if rule_path.resolve() not in resolved_refs:
                issues.append(
                    Issue(
                        "WARNING",
                        rel_str(rule_path, project_root),
                        f"`{trigger}` 规则尚未被根 `AGENTS.md` / `CLAUDE.md` 索引引用，Codex/Claude 等代理可能无法发现",
                    )
                )

    unique_checked = {p.resolve() for p in checked}
    if not unique_checked:
        issues.append(
            Issue(
                "ERROR",
                ".",
                "未检测到任何规则文件或入口（如 `AGENTS.md`、`CLAUDE.md`、`.agents/rules/*.md`、`docs/rules/*.md`）",
            )
        )

    errors = sum(1 for item in issues if item.severity == "ERROR")
    warnings = sum(1 for item in issues if item.severity == "WARNING")
    summary = {
        "checked_files": len(unique_checked),
        "errors": errors,
        "warnings": warnings,
    }
    return issues, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验项目多代理规则文件结构、语法与预算。")
    parser.add_argument("project_root", help="待校验的项目根目录路径")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出校验结果")
    parser.add_argument("--exclude", action="append", default=[], help="追加需要忽略的目录名（可多次传入）")
    args = parser.parse_args(argv)

    root = Path(args.project_root).resolve()
    issues, summary = validate_project(root, extra_excludes=args.exclude)

    if args.json:
        payload = {
            "project_root": str(root),
            "summary": summary,
            "issues": [asdict(item) for item in issues],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Rules Validation: {root}")
        print(
            f"Checked files: {summary['checked_files']} | "
            f"Errors: {summary['errors']} | Warnings: {summary['warnings']}"
        )
        for item in issues:
            print(f"[{item.severity}] {item.file}: {item.message}")

    return 1 if summary["errors"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
