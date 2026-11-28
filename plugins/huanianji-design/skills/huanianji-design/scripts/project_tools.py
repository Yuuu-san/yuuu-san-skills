"""为显式请求的项目级 Impeccable hook 和快捷方式准备上游要求的本地入口。"""
import argparse
import filecmp
import shutil
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "toolkit" / "impeccable"
ENTRY = """---
name: impeccable
description: 已启用项目快捷方式与检测钩子的兼容入口。仅在被旧名称明确调用时转到雨伞设计。
---

将命令名与参数原样交给雨伞设计 huanianji-design 的专项方法索引，沿用其项目规范和授权范围。
"""
POLICY = "policy:\n  allow_implicit_invocation: false\n"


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
        if ((target / "SKILL.md").read_text(encoding="utf-8") != ENTRY
                or (target / "agents/openai.yaml").read_text(encoding="utf-8") != POLICY
                or any(not filecmp.cmp(src, target / src.relative_to(TOOL), shallow=False) for src in files)):
            raise ValueError("项目已有其他安装或本地修改；请沿用或核对它，避免覆盖。")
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    try:
        print(prepare(parser.parse_args().project))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
