"""为显式请求的项目级 Impeccable hook 和快捷方式准备上游要求的本地入口。"""
import argparse
import filecmp
import json
import os
import subprocess
import shutil
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "toolkit" / "impeccable"
ENTRY = """---
name: impeccable
description: 已启用项目快捷方式与检测钩子的兼容入口。仅在被旧名称明确调用时转到雨伞设计。
---

将命令名与参数原样交给雨伞设计 yuuu-san-design 的专项方法索引，沿用其项目规范和授权范围。
"""
POLICY = "policy:\n  allow_implicit_invocation: false\n"


def check_entry(path, expected, migrate=True):
    if path.resolve() != path:
        raise ValueError("技能入口经过链接，请核对项目文件。")
    current = path.read_text(encoding="utf-8")
    if current == expected:
        return
    legacy = (expected.replace("雨伞设计 yuuu-san-design 的", f"雨伞设计 {name} 的")
              for name in ("yuuu-san", "huanianji-design"))
    if current not in legacy:
        raise ValueError("技能入口含有项目自己的修改，请核对后再更新。")
    if migrate:
        with tempfile.TemporaryDirectory(dir=path.parent) as temporary:
            staged = Path(temporary) / path.name
            staged.write_text(expected, encoding="utf-8")
            if path.read_text(encoding="utf-8") != current:
                raise ValueError("技能入口已并发更新，请重试。")
            os.replace(staged, path)


def prepare(project):
    project = project.resolve(strict=True)
    if not project.is_dir():
        raise ValueError("目标必须是项目目录。")
    target = project / ".agents" / "skills" / "impeccable"
    if target.resolve() != target:
        raise ValueError("项目入口经过链接，请核对项目既有安装。")
    files = [p for p in (TOOL / "scripts").rglob("*") if p.is_file()]
    files += [TOOL / name for name in ("LICENSE", "NOTICE.md", "modern-screenshot-MIT.txt", "platform-design-skills-MIT.txt")]
    if target.exists():
        if ((target / "agents/openai.yaml").read_text(encoding="utf-8") != POLICY
                or any(not filecmp.cmp(src, target / src.relative_to(TOOL), shallow=False) for src in files)):
            raise ValueError("项目已有其他安装或本地修改；请沿用或核对它，避免覆盖。")
        check_entry(target / "SKILL.md", ENTRY)
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
        staging = Path(temporary) / "impeccable"
        for src in files:
            out = staging / src.relative_to(TOOL)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, out)
        (staging / "agents").mkdir()
        (staging / "agents/openai.yaml").write_text(POLICY, encoding="utf-8")
        (staging / "SKILL.md").write_text(ENTRY, encoding="utf-8")
        staging.rename(target)
    return target


def shortcut(project, name, remove):
    if name not in json.loads((TOOL / "scripts/command-metadata.json").read_text(encoding="utf-8")):
        raise ValueError("未知的界面设计命令。")
    root = project.resolve(strict=True)
    dest = root / ".agents" / "skills" / name
    if not root.is_dir() or dest.resolve() != dest:
        raise ValueError("请核对项目和快捷方式的真实路径。")
    entry = f"---\nname: {name}\ndescription: 雨伞设计 {name} 显式快捷方式。\n---\n\n使用雨伞设计 yuuu-san-design 的 {name} 专项，沿用传入的目标和参数。\n"
    files = {"SKILL.md": entry, "agents/openai.yaml": POLICY}
    if dest.exists():
        if (any(p.is_symlink() or p.resolve() != p for p in dest.rglob("*"))
                or {p.relative_to(dest).as_posix() for p in dest.rglob("*")} != set(files) | {"agents"}
                or (dest / "agents/openai.yaml").read_text(encoding="utf-8") != POLICY):
            raise ValueError("同名快捷方式已有其他内容，请核实归属。")
        check_entry(dest / "SKILL.md", entry, migrate=not remove)
        if remove:
            for name in files:
                (dest / name).unlink()
            (dest / "agents").rmdir()
            dest.rmdir()
    elif not remove:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
            stage = Path(temp) / name
            (stage / "agents").mkdir(parents=True)
            for filename, value in files.items():
                (stage / filename).write_text(value, encoding="utf-8")
            stage.rename(dest)
    return dest


def enable_hooks(project):
    target = prepare(project)
    project = project.resolve()
    manifest = project / ".codex/hooks.json"
    if manifest.resolve() != manifest:
        raise ValueError("钩子配置经过链接，请核对归属。")
    launcher = TOOL / "scripts/impeccable"
    cmd = [str(launcher.with_suffix(".cmd"))] if os.name == "nt" else ["sh", str(launcher)]
    subprocess.run([*cmd, "hooks", "on"], cwd=project, check=True)
    original = manifest.read_bytes()
    config = json.loads(original)
    native = '".agents/skills/impeccable/scripts/impeccable" hook'
    windows = r'cmd /c if exist ".agents\skills\impeccable\scripts\impeccable.cmd" ".agents\skills\impeccable\scripts\impeccable.cmd" hook'
    changed = False
    for kind in ("PostToolUse", "Stop"):
        found = 0
        for group in config["hooks"].get(kind, []):
            for hook in group.get("hooks", []):
                if hook.get("commandWindows") == windows and hook.get("command") in (native, "sh " + native):
                    found += 1
                    if hook["command"] == native:
                        hook["command"] = "sh " + native
                        changed = True
        if found != 1:
            raise ValueError(f"请核对 {kind} 的项目钩子，预期一个，实际 {found}。")
    if changed:
        # Git 在 Windows 创建的新脚本通常不记录可执行位，POSIX 钩子显式使用 sh。
        with tempfile.NamedTemporaryFile("w", dir=manifest.parent, delete=False, encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
            f.write("\n")
            staged = Path(f.name)
        try:
            if manifest.read_bytes() != original:
                raise ValueError("钩子配置已并发更新，请重新检查。")
            os.replace(staged, manifest)
        finally:
            staged.unlink(missing_ok=True)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--pin", metavar="COMMAND")
    action.add_argument("--unpin", metavar="COMMAND")
    action.add_argument("--enable-hooks", action="store_true")
    args = parser.parse_args()
    try:
        if args.pin or args.unpin:
            print(shortcut(args.project, args.pin or args.unpin, bool(args.unpin)))
        elif args.enable_hooks:
            print(enable_hooks(args.project))
        else:
            print(prepare(args.project))
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
