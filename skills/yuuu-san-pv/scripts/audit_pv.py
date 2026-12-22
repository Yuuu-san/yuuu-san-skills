#!/usr/bin/env python3
"""
《雨伞pv》L0 确定性红/绿门禁对账脚本（纯 Python 标准库）：
1. 校验 manifest 时间轴连续性（含首镜起点提醒、无重叠、无空洞）；
2. 校验权威歌词/LRC 100% 频次覆盖率（过滤 LRC 元数据头、支持全角标点与多时间戳、剥除 JS 注释并仅比对字符串字面量）；
3. 校验防平庸结构约束（在全量 scenes 上连续追踪，消除跨批接缝盲区；校验静态横幅 <=20%、连续外壳 <=2、极性反转）；
4. 跨帧率安全换算并分离人声激活区与低频鼓点，量化输出 |Δframe| 中位数与最大值并预警系统性抢拍。
存在 FAIL 项时以退出码 1 阻断，全通过则以退出码 0 放行。
"""

import argparse
import json
import os
import re
import statistics
import sys
from collections import Counter

sys.dont_write_bytecode = True


_REGEX_PREFIX_KEYWORDS = frozenset(
    {
        "return",
        "case",
        "throw",
        "else",
        "typeof",
        "void",
        "delete",
        "in",
        "instanceof",
        "of",
        "await",
        "yield",
        "do",
        "export",
        "default",
    }
)


def _read_js_regex(text: str, start: int) -> int:
    """从 '/' 起读取 JS 正则字面量（兼容字符类 [...] 内的 /、引号与注释符）及标志位。"""
    i = start + 1
    n = len(text)
    in_class = False
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch in "\r\n":
            return i
        if ch == "[":
            in_class = True
        elif ch == "]" and in_class:
            in_class = False
        elif ch == "/" and not in_class:
            i += 1
            while i < n and text[i].isalpha():
                i += 1
            return i
        i += 1
    return n


def _read_js_template(text: str, start: int) -> tuple[str, int, list[str]]:
    """从反引号起读取 JS 模板字符串，完整跟踪 ${...} 嵌套插值并返回 (静态文本, 结束位置, 插值内字符串列表)。"""
    i = start + 1
    n = len(text)
    chars: list[str] = []
    inner_strings: list[str] = []
    escapes = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "'": "'", '"': '"', "`": "`", "$": "$"}
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            chars.append(escapes.get(nxt, nxt))
            i += 2
            continue
        if text.startswith("${", i):
            chars.append(" ")
            j = i + 2
            depth = 1
            allow_r = True
            while j < n and depth > 0:
                kind, nxt, allow_r = _advance_js_token(text, j, allow_r)
                if kind == "str":
                    if text[j] == "`":
                        sub_s, _, sub_inner = _read_js_template(text, j)
                        if sub_s.strip():
                            inner_strings.append(sub_s)
                        inner_strings.extend(sub_inner)
                    else:
                        sub_s, _ = _read_js_string(text, j)
                        if sub_s.strip():
                            inner_strings.append(sub_s)
                elif kind == "ch":
                    if text[j] == "{":
                        depth += 1
                        allow_r = True
                    elif text[j] == "}":
                        depth -= 1
                        allow_r = False
                j = nxt
            i = j
            continue
        if ch == "`":
            return "".join(chars), i + 1, inner_strings
        chars.append(ch)
        i += 1
    return "".join(chars), n, inner_strings


def _advance_js_token(text: str, i: int, allow_regex: bool) -> tuple[str, int, bool]:
    """扫描单个 JS 词法单元，返回 (kind, next_idx, next_allow_regex)。"""
    n = len(text)
    ch = text[i]
    if ch == "`":
        _, end_t, _ = _read_js_template(text, i)
        return "str", end_t, False
    if ch in ('"', "'"):
        _, end_s = _read_js_string(text, i)
        return "str", end_s, False
    if text.startswith("//", i):
        nl = text.find("\n", i)
        return "comment", n if nl == -1 else nl, allow_regex
    if text.startswith("/*", i):
        end_c = text.find("*/", i + 2)
        return "comment", n if end_c == -1 else end_c + 2, allow_regex
    if ch == "/" and allow_regex:
        return "regex", _read_js_regex(text, i), False
    if ch.isalpha() or ch in ("_", "$"):
        j = i + 1
        while j < n and (text[j].isalnum() or text[j] in ("_", "$")):
            j += 1
        k = i - 1
        while k >= 0 and text[k] in " \t\r\n":
            k -= 1
        is_member_prop = k >= 0 and text[k] == "."
        return "ident", j, (False if is_member_prop else text[i:j] in _REGEX_PREFIX_KEYWORDS)
    if ch.isdigit():
        j = i + 1
        while j < n and (text[j].isalnum() or text[j] in (".", "_")):
            j += 1
        return "num", j, False
    if ch in ("+", "-") and i + 1 < n and text[i + 1] == ch:
        return "incdec", i + 2, False
    if ch in "=(,:[!&|?;{}~^+-*%<>/":
        next_allow = True
    elif ch in ")]":
        next_allow = False
    else:
        next_allow = allow_regex
    return "ch", i + 1, next_allow


def strip_js_comments(text: str) -> str:
    """移除 JS 单行与块级注释（保留字符串、模板字符串与正则字面量内的 //、/*）。"""
    out = []
    i = 0
    n = len(text)
    allow_regex = True
    while i < n:
        kind, nxt, allow_regex = _advance_js_token(text, i, allow_regex)
        if kind != "comment":
            out.append(text[i:nxt])
        elif text.startswith("/*", i):
            out.append(" ")
        i = nxt
    return "".join(out)


def _find_matching_bracket(text: str, open_idx: int, open_ch: str, close_ch: str) -> int:
    """支持字符串转义与 JS 正则字面量的括号匹配。"""
    depth = 0
    allow_regex = True
    i = open_idx
    n = len(text)
    while i < n:
        kind, nxt, allow_regex = _advance_js_token(text, i, allow_regex)
        if kind == "ch":
            ch = text[i]
            if ch == open_ch:
                depth += 1
                allow_regex = True
            elif ch == close_ch:
                depth -= 1
                allow_regex = False
                if depth == 0:
                    return nxt
        i = nxt
    return -1


def _read_js_string(text: str, start: int) -> tuple[str, int]:
    """从引号位置起读取字符串并反转义，返回 (内容, 结束下一位置)。"""
    quote = text[start]
    i = start + 1
    n = len(text)
    chars = []
    escapes = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "'": "'", '"': '"', "`": "`"}
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            chars.append(escapes.get(nxt, nxt))
            i += 2
            continue
        if ch == quote:
            return "".join(chars), i + 1
        chars.append(ch)
        i += 1
    return "".join(chars), n


def _extract_string_or_template(text: str, start: int) -> tuple[str, int, list[str]]:
    """读取普通字符串或支持 ${...} 的模板字符串，返回 (主文本, 结束位置, 插值内字符串列表)。"""
    if text[start] == "`":
        return _read_js_template(text, start)
    s, nxt = _read_js_string(text, start)
    return s, nxt, []


def _find_top_level_comma(block: str, start: int, limit: int) -> int:
    """从对象成员内部起按 () / {} / [] 深度与字符串/正则/注释词法推进至下一个顶层逗号位置。"""
    i = start
    paren_d = 0
    brace_d = 0
    bracket_d = 0
    allow_r = True
    while i < limit:
        kind, nxt, allow_r = _advance_js_token(block, i, allow_r)
        if kind == "ch":
            c = block[i]
            if c == "(":
                paren_d += 1
            elif c == ")":
                paren_d = max(0, paren_d - 1)
            elif c == "{":
                brace_d += 1
            elif c == "}":
                brace_d = max(0, brace_d - 1)
            elif c == "[":
                bracket_d += 1
            elif c == "]":
                bracket_d = max(0, bracket_d - 1)
            elif c == "," and paren_d == 0 and brace_d == 0 and bracket_d == 0:
                return i
        i = nxt
    return limit


def _extract_js_object_fields(block: str) -> dict:
    """仅扫描对象最外层属性（跳过嵌套子对象、方法简写、计算属性与展开表达式），兼容引号键名、模板字符串与字符串数组。"""
    item: dict = {}
    i = 1  # 跳过外层 '{'
    n = len(block) - 1

    while i < n:
        # 跳过空白与逗号
        while i < n and block[i] in " \t\r\n,":
            i += 1
        if i >= n:
            break

        # 跳过意外嵌套块
        if block[i] == "{":
            end = _find_matching_bracket(block, i, "{", "}")
            i = end if end != -1 else n
            continue

        # 解析键名（标识符或引号字符串；计算属性/展开/生成器方法跳至顶层逗号）
        key = None
        if block[i] in ('"', "'"):
            key, i = _read_js_string(block, i)
        else:
            m = re.match(r"([A-Za-z_$][A-Za-z0-9_$]*)", block[i:])
            if m:
                key = m.group(1)
                i += len(key)
            else:
                i = _find_top_level_comma(block, i, n)
                continue

        while i < n and block[i] in " \t\r\n":
            i += 1
        if i >= n or block[i] != ":":
            # 方法简写 render(ctx){...}、async/getter 或简写属性，按词法与括号深度跳至顶层逗号
            i = _find_top_level_comma(block, i, n)
            continue
        i += 1  # 跳过 ':'
        while i < n and block[i] in " \t\r\n":
            i += 1
        if i >= n:
            break

        # 解析顶层属性值
        ch = block[i]
        val = None
        if ch in ('"', "'", "`"):
            s, i, extra = _extract_string_or_template(block, i)
            val = " ".join(x for x in [s, *extra] if x.strip()) if extra else s
        elif ch == "[":
            end = _find_matching_bracket(block, i, "[", "]")
            arr_slice = block[i:end] if end != -1 else block[i:n]
            # 若数组内全是字符串（如 lyrics: [...]），拼接为纯文本供唱词核对
            strs = []
            j = 1
            allow_r = True
            while j < len(arr_slice) - 1:
                kind, nxt, allow_r = _advance_js_token(arr_slice, j, allow_r)
                if kind == "str":
                    s, _, extra = _extract_string_or_template(arr_slice, j)
                    for part in [s, *extra]:
                        if part.strip():
                            strs.append(part)
                j = nxt
            if strs:
                val = " ".join(strs)
            i = end if end != -1 else n
        elif ch == "{":
            # 显式跳过嵌套子对象（例如 meta: { batch: 99 }），绝不污染外层字段
            end = _find_matching_bracket(block, i, "{", "}")
            i = end if end != -1 else n
        else:
            start_v = i
            i = _find_top_level_comma(block, i, n)
            raw_v = block[start_v:i].strip()
            if raw_v == "true":
                val = True
            elif raw_v == "false":
                val = False
            elif re.fullmatch(r"-?\d+(?:\.\d+)?", raw_v):
                val = float(raw_v) if "." in raw_v else int(raw_v)

        if key is not None and val is not None:
            item[key] = val

    return item


def parse_manifest(path: str) -> tuple[int, list[dict]]:
    """支持解析标准 JSON 或 JS 模块（含 SCENES_MANIFEST 或含场景时间轴对象的数组）。"""
    with open(path, "r", encoding="utf-8-sig") as f:
        raw = f.read()

    if path.lower().endswith(".json"):
        data = json.loads(raw)
        if isinstance(data, list):
            return 60, data
        return int(data.get("fps", 60)), data.get("scenes", [])

    cleaned = strip_js_comments(raw)
    fps_match = re.search(r"\bFPS\s*=\s*(\d+)", cleaned)
    fps = int(fps_match.group(1)) if fps_match else 60

    arr_match = re.search(r"SCENES_MANIFEST\s*=\s*\[", cleaned)
    arr_body = None
    if arr_match:
        s_idx = arr_match.end() - 1
        e_idx = _find_matching_bracket(cleaned, s_idx, "[", "]")
        if e_idx == -1:
            raise ValueError(f"'{path}' 中的 SCENES_MANIFEST 数组括号未闭合")
        arr_body = cleaned[s_idx:e_idx]
    else:
        # 找不到 SCENES_MANIFEST 时，按词法跳过字符串与正则字面量，再寻找含 startSec/startFrame 的数组
        idx = 0
        allow_r = True
        n_clean = len(cleaned)
        while idx < n_clean:
            kind, nxt, allow_r = _advance_js_token(cleaned, idx, allow_r)
            if kind == "ch" and cleaned[idx] == "[":
                end = _find_matching_bracket(cleaned, idx, "[", "]")
                if end == -1:
                    break
                cand = cleaned[idx:end]
                if re.search(r'["\']?(?:startSec|startFrame)["\']?\s*:', cand):
                    arr_body = cand
                    break
                idx = end
                allow_r = False
                continue
            idx = nxt

    if arr_body is None:
        raise ValueError(f"无法在 '{path}' 中找到包含场景时间字段的场景数组")

    # 抽取数组中所有顶层 {...} 对象（跳过字符串与正则字面量内的 '{'）
    scenes = []
    i = 1
    n = len(arr_body) - 1
    allow_r = True
    while i < n:
        kind, nxt, allow_r = _advance_js_token(arr_body, i, allow_r)
        if kind == "ch" and arr_body[i] == "{":
            end = _find_matching_bracket(arr_body, i, "{", "}")
            if end == -1:
                break
            scenes.append(_extract_js_object_fields(arr_body[i:end]))
            i = end
            allow_r = False
            continue
        i = nxt
    return fps, scenes


def normalize_text(s: str) -> str:
    """去除中英文/俄文标点（含全角逗号、括号、引号）与空白以便核对唱词覆盖。"""
    return re.sub(
        r'[\s\.,!\?;:\'"“”‘’、。，！？；：·…—～~\-/\(\)（）\[\]【】「」『』《》〈〉]+',
        "",
        s,
    ).lower()


def load_lyrics_lines(path: str) -> list[tuple[float | None, str]]:
    """读取纯文本或 LRC（支持过滤元数据头并展开双/多时间戳行）。"""
    lines = []
    lrc_re = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
    meta_re = re.compile(r"^\[(?:ti|ar|al|by|offset|length|re|ve):.*\]$", re.I)
    with open(path, "r", encoding="utf-8-sig") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or meta_re.match(line):
                continue
            timestamps = lrc_re.findall(line)
            content = lrc_re.sub("", line).strip()
            if not content or re.match(r"^(ti|ar|al|by|offset):", content, re.I):
                continue
            if timestamps:
                for mm, ss in timestamps:
                    lines.append((int(mm) * 60.0 + float(ss), content))
            else:
                lines.append((None, content))
    return lines


def collect_scenes_string_literals(scenes_dir: str) -> list[str]:
    """剥除 JS 注释后仅提取真实字符串与模板字面量内容，防止注释漏词或代码关键字误命中。"""
    literals: list[str] = []
    if not scenes_dir or not os.path.isdir(scenes_dir):
        return literals
    for root, _, files in os.walk(scenes_dir):
        for fn in sorted(files):
            if not fn.endswith((".js", ".ts", ".json")):
                continue
            with open(os.path.join(root, fn), "r", encoding="utf-8-sig", errors="ignore") as f:
                raw = f.read()
            cleaned = strip_js_comments(raw) if fn.endswith((".js", ".ts")) else raw
            i = 0
            n = len(cleaned)
            allow_r = True
            while i < n:
                kind, nxt, allow_r = _advance_js_token(cleaned, i, allow_r)
                if kind == "str":
                    s, _, extra = _extract_string_or_template(cleaned, i)
                    for part in [s, *extra]:
                        if part.strip():
                            literals.append(part)
                i = nxt
    return literals


def run_audit(
    fps: int,
    scenes: list[dict],
    lyrics_path: str,
    scenes_dir: str,
    audio_events_path: str,
    batch_filter: str,
    strict: bool,
) -> tuple[int, int]:
    fails = 0
    warns = 0

    def fail(msg: str) -> None:
        nonlocal fails
        fails += 1
        print(f"[FAIL] {msg}")

    def warn(msg: str) -> None:
        nonlocal warns
        warns += 1
        print(f"[WARN] {msg}")

    def ok(msg: str) -> None:
        print(f"[PASS] {msg}")

    if not scenes:
        fail("manifest 中没有解析到任何 Scene")
        return fails, warns

    target_indices = {
        idx
        for idx, s in enumerate(scenes)
        if not batch_filter or str(s.get("batch", "")) == str(batch_filter)
    }
    if not target_indices:
        fail(f"未找到 batch={batch_filter} 对应的 Scene")
        return fails, warns

    # 1. 时间轴连续性与单调性检查
    prev_end = None
    tl_errors = 0
    first_start = None
    for idx, s in enumerate(scenes):
        sid = s.get("id", f"#{idx+1}")
        st = s.get("startSec")
        et = s.get("endSec")
        if st is None or et is None:
            if "startFrame" in s and "endFrame" in s:
                st = s["startFrame"] / float(fps)
                et = s["endFrame"] / float(fps)
            else:
                fail(f"{sid} 缺少 startSec/endSec 或 startFrame/endFrame")
                tl_errors += 1
                continue
        if idx == 0:
            first_start = st
        if et <= st:
            fail(f"{sid} 时长非法: start={st}, end={et}")
            tl_errors += 1
        if prev_end is not None:
            gap = st - prev_end
            if gap < -0.02:
                fail(f"{sid} 与上一镜时间重叠 {-gap:.3f}s (prevEnd={prev_end}, start={st})")
                tl_errors += 1
            elif gap > 0.05:
                fail(f"{sid} 与上一镜存在 {gap:.3f}s 空白断层 (prevEnd={prev_end}, start={st})")
                tl_errors += 1
        prev_end = et

    if first_start is not None and first_start > 0.05:
        warn(f"首镜起止于 {first_start:.2f}s（前 {first_start:.2f}s 为无场景空白，请确认是否有意设计）")
    if tl_errors == 0 and prev_end is not None:
        ok(f"时间轴连续性校验通过：共 {len(scenes)} 镜，总时长 {prev_end:.3f}s ({int(round(prev_end * fps))} 帧 @ {fps}fps)")

    # 2. 防平庸结构检查（在全量 scenes 上追踪上下文，消除跨批接缝盲区！）
    prev_layout = None
    same_shell_run = 0
    prev_shell = None
    missing_energy = 0
    missing_layout = 0
    layout_errors = 0
    shell_errors = 0
    banner_count = 0
    polarity_switches = 0
    prev_pol = None

    for idx, s in enumerate(scenes):
        sid = s.get("id", f"#{idx+1}")
        in_target = idx in target_indices
        layout = s.get("layoutArchetype") or s.get("layout")
        if not layout:
            if in_target:
                missing_layout += 1
            prev_layout = None  # 空缺重置，避免跨非相邻镜误报
        else:
            if layout == prev_layout and in_target:
                fail(f"{sid} 与上一镜复用了相同的 layoutArchetype='{layout}'")
                layout_errors += 1
            prev_layout = layout

        shell = s.get("shell") or s.get("wrapper")
        if shell and str(shell).lower() not in ("none", "null", ""):
            if shell == prev_shell:
                same_shell_run += 1
                if same_shell_run > 2 and in_target:
                    fail(f"{sid} 连续 {same_shell_run} 镜套用同一外壳 shell='{shell}'（上限 2 镜）")
                    shell_errors += 1
            else:
                prev_shell = shell
                same_shell_run = 1
        else:
            prev_shell = None
            same_shell_run = 0

        if in_target and not (s.get("energyTier") or s.get("energy")):
            missing_energy += 1

        sub_style = str(s.get("subtitleStyle") or "").lower()
        if sub_style == "static-banner" or s.get("bannerOnly") is True:
            if in_target:
                banner_count += 1

        pol = s.get("polarity")
        if pol:
            if prev_pol is not None and pol != prev_pol:
                polarity_switches += 1
            prev_pol = pol

    if missing_layout > 0:
        msg = f"{missing_layout} 个 Scene 未显式标注 layoutArchetype"
        if strict:
            fail(msg)
        else:
            warn(msg + "（建议补全以便自动防撞车）")
    elif layout_errors == 0:
        ok("相邻镜头 layoutArchetype 差异校验通过（含跨批接缝）")

    if shell_errors == 0:
        ok("包装外壳连续复用上限（<=2 镜）校验通过")

    if missing_energy > 0:
        msg = f"{missing_energy} 个 Scene 未标注 energyTier (E1/E2/E3)"
        if strict:
            fail(msg)
        else:
            warn(msg)

    target_total = len(target_indices)
    banner_ratio = banner_count / float(target_total)
    if banner_ratio > 0.20:
        fail(f"静态横幅字幕占比 {banner_count}/{target_total} ({banner_ratio*100:.1f}%) 超过上限 20%")
    elif banner_count > 0:
        ok(f"静态横幅字幕占比 {banner_count}/{target_total} ({banner_ratio*100:.1f}% <= 20%)")

    if not batch_filter and len(scenes) >= 6 and polarity_switches < 3:
        warn(f"全片色彩极性仅反转 {polarity_switches} 次（建议 >= 3 次大跨度极性反转）")

    # 3. 权威唱词覆盖率与频次校验
    if lyrics_path:
        if not os.path.isfile(lyrics_path):
            fail(f"找不到歌词文件 '{lyrics_path}'")
        else:
            lyric_lines = load_lyrics_lines(lyrics_path)
            manifest_texts = []
            for s in scenes:
                parts = [str(s[k]) for k in ("title", "lyric", "lyrics", "text") if k in s and isinstance(s[k], str)]
                if parts:
                    manifest_texts.append(" ".join(parts))
            code_literals = collect_scenes_string_literals(scenes_dir) if scenes_dir else []

            # 分别统计 manifest 场景文本池与场景代码字符串字面量池中的出现次数，取较大值防单遍去重漏查
            norm_manifest_pool = "\n".join(normalize_text(x) for x in manifest_texts)
            norm_code_pool = "\n".join(normalize_text(x) for x in code_literals)

            req_counts = Counter()
            sample_raw: dict[str, tuple[float | None, str]] = {}
            for ts, line in lyric_lines:
                nl = normalize_text(line)
                if not nl:
                    continue
                req_counts[nl] += 1
                sample_raw.setdefault(nl, (ts, line))

            missing_cnt = 0
            for nl, need in req_counts.items():
                got_m = norm_manifest_pool.count(nl)
                got_c = norm_code_pool.count(nl)
                # 若指定了 --scenes-dir，强制校验实际渲染代码字池，防止仅在 manifest.js 写词绕过门禁
                got = got_c if scenes_dir else got_m
                if got < need:
                    ts, raw_line = sample_raw[nl]
                    ts_lbl = f"@{ts:.2f}s " if ts is not None else ""
                    if got == 0:
                        fail(f"唱词遗漏: {ts_lbl}'{raw_line}' 未出现在 manifest 或 scenes 字符串字面量中")
                    else:
                        fail(f"重复唱词缺失: '{raw_line}' 权威歌词共 {need} 遍，工程仅覆盖 {got} 遍")
                    missing_cnt += 1

            if missing_cnt == 0:
                ok(f"唱词覆盖率与频次 100% 通过（共 {len(lyric_lines)} 句）")

    # 4. 跨 fps 安全的声学卡点对账与抢拍检测
    if audio_events_path:
        if not os.path.isfile(audio_events_path):
            fail(f"找不到显式指定的音频特征文件 '{audio_events_path}'")
        else:
            with open(audio_events_path, "r", encoding="utf-8-sig") as f:
                ev = json.load(f)
            ev_fps = float(ev.get("fps") or fps)

            def to_manifest_frame(item: dict, sec_key: str, frame_key: str) -> int:
                if sec_key in item:
                    return int(round(float(item[sec_key]) * fps))
                return int(round(float(item[frame_key]) * fps / ev_fps))

            beat_frames = sorted(
                {to_manifest_frame(p, "timeSec", "frame") for p in ev.get("lowPeaks", [])}
                | {to_manifest_frame(p, "timeSec", "frame") for p in ev.get("peaks", [])}
            )
            vocal_frames = sorted(
                {to_manifest_frame(v, "startSec", "startFrame") for v in ev.get("vocalSegments", [])}
            )
            all_anchors = sorted(set(beat_frames) | set(vocal_frames))

            if all_anchors:
                rush_thresh = max(1, int(round(15.0 * fps / 60.0)))
                far_thresh = max(1, int(round(10.0 * fps / 60.0)))
                deltas = []
                early_rushes = []
                far_cuts = []
                for idx in sorted(target_indices):
                    s = scenes[idx]
                    sf = s.get("startFrame")
                    if sf is None and "startSec" in s:
                        sf = int(round(s["startSec"] * fps))
                    if sf is None or sf == 0:
                        continue
                    has_vocal = bool(s.get("lyric") or s.get("lyrics") or s.get("text"))
                    used_vocal = bool(has_vocal and vocal_frames)
                    pool = vocal_frames if used_vocal else all_anchors
                    anchor_kind = "人声激活" if used_vocal else "音频事件锚点"
                    nearest = min(pool, key=lambda af: abs(af - sf))
                    signed_diff = nearest - sf  # >0 表示画面早于人声/锚点开场（抢拍）
                    abs_diff = abs(signed_diff)
                    deltas.append(abs_diff)
                    if signed_diff >= rush_thresh:
                        early_rushes.append((s.get("id", "?"), sf, nearest, signed_diff, anchor_kind))
                    if abs_diff > far_thresh:
                        far_cuts.append((s.get("id", "?"), sf, nearest, abs_diff, anchor_kind))

                if deltas:
                    med = statistics.median(deltas)
                    mx = max(deltas)
                    eq_note = f" (等效 60fps: 中位数={med * 60.0 / fps:.1f}F, 最大={mx * 60.0 / fps:.1f}F)" if fps != 60 else ""
                    print(f"[INFO] 声学事件对齐 |Δframe| 统计 (@{fps}fps): 中位数={med:.1f}F, 最大={mx}F{eq_note} (样本={len(deltas)})")
                if early_rushes:
                    for sid, sf, nearest, rush, anchor_kind in early_rushes[:5]:
                        warn(f"抢拍预警: {sid} 入镜帧 F{sf} 提前于最近{anchor_kind} F{nearest} 达 {rush} 帧（>={rush_thresh}F @ {fps}fps，请核对是否为器乐前摇）")
                if far_cuts:
                    for sid, sf, nearest, diff, anchor_kind in far_cuts[:6]:
                        warn(f"{sid} 入镜帧 F{sf} 距离最近{anchor_kind} F{nearest} 相差 {diff} 帧（>{far_thresh}F @ {fps}fps）")
                elif deltas:
                    ok(f"全部目标镜头入镜帧均落在音频事件 ±{far_thresh} 帧窗口内 (@{fps}fps)")

    return fails, warns


def main() -> None:
    parser = argparse.ArgumentParser(description="《雨伞pv》L0 确定性红/绿门禁对账脚本")
    parser.add_argument("--manifest", required=True, help="manifest.js / storyboard.json 路径")
    parser.add_argument("--lyrics", default="", help="权威歌词文件（纯文本或 LRC，可选）")
    parser.add_argument("--scenes-dir", default="", help="场景源码目录（仅提取字符串字面量核对唱词，可选）")
    parser.add_argument("--audio-events", default="", help="analyze_audio.py 输出的 JSON 路径（可选）")
    parser.add_argument("--batch", default="", help="仅上报指定 batch 编号错误（仍基于全量上下文校验跨批接缝）")
    parser.add_argument("--strict", action="store_true", help="严格模式：缺少 layoutArchetype 或 energyTier 时直接判 FAIL")
    args = parser.parse_args()

    if not os.path.isfile(args.manifest):
        print(f"[FAIL] 找不到 manifest 文件: {args.manifest}", file=sys.stderr)
        sys.exit(1)

    fps, scenes = parse_manifest(args.manifest)
    fails, warns = run_audit(
        fps,
        scenes,
        args.lyrics,
        args.scenes_dir,
        args.audio_events,
        args.batch,
        args.strict,
    )
    print(f"--- AUDIT SUMMARY: {fails} FAIL, {warns} WARN ---")
    sys.exit(1 if fails > 0 else 0)


if __name__ == "__main__":
    main()
