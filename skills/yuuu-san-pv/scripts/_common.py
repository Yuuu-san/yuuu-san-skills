#!/usr/bin/env python3
"""
《雨伞pv》公共工具模块（纯 Python 标准库，严禁在模块顶层导入 numpy 或 Pillow）：
- 禁止生成 __pycache__ 字节码污染技能包目录
- 自动探测 ffmpeg / ffprobe（支持环境变量、PATH 与 Windows WinGet/Scoop/常见安装路径）
- 加载系统中文字体（仅在需要绘制图片标题时延迟导入 PIL.ImageFont）
- 解析 #RGB / #RRGGBB 十六进制颜色
"""

import glob
import os
import shutil
import sys

sys.dont_write_bytecode = True


def _find_media_tool(tool_name: str, env_var: str) -> str | None:
    """依次探测环境变量、PATH 与 Windows 常见安装路径下的媒体工具。"""
    env_bin = os.environ.get(env_var)
    if env_bin and os.path.isfile(env_bin):
        return env_bin

    in_path = shutil.which(tool_name)
    if in_path:
        return in_path

    exe = f"{tool_name}.exe" if os.name == "nt" else tool_name
    candidates: list[str] = []

    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        user_profile = os.environ.get("USERPROFILE", "")
        if local_app:
            # 1) WinGet Links 快捷入口
            candidates.append(os.path.join(local_app, "Microsoft", "WinGet", "Links", exe))
            # 2) WinGet Packages（不限 Gyan，兼容 BtbN 等任意 FFmpeg 包）
            candidates.extend(
                glob.glob(
                    os.path.join(
                        local_app,
                        "Microsoft",
                        "WinGet",
                        "Packages",
                        "*FFmpeg*",
                        "**",
                        exe,
                    ),
                    recursive=True,
                )
            )
            candidates.extend(
                glob.glob(
                    os.path.join(
                        local_app,
                        "Microsoft",
                        "WinGet",
                        "Packages",
                        "*ffmpeg*",
                        "**",
                        exe,
                    ),
                    recursive=True,
                )
            )
            candidates.extend(
                glob.glob(os.path.join(local_app, "Programs", "ffmpeg*", "bin", exe))
            )
        if user_profile:
            candidates.append(os.path.join(user_profile, "scoop", "shims", exe))
        candidates.extend(
            [
                rf"C:\Program Files\ffmpeg\bin\{exe}",
                rf"C:\ffmpeg\bin\{exe}",
            ]
        )
    else:
        candidates.extend(
            [
                f"/usr/local/bin/{tool_name}",
                f"/opt/homebrew/bin/{tool_name}",
                f"/usr/bin/{tool_name}",
            ]
        )

    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def find_ffmpeg() -> str | None:
    return _find_media_tool("ffmpeg", "FFMPEG_EXE")


def find_ffprobe() -> str | None:
    ffprobe = _find_media_tool("ffprobe", "FFPROBE_EXE")
    if ffprobe:
        return ffprobe
    # 若仅找到 ffmpeg，检查同目录下是否有 ffprobe
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        exe = "ffprobe.exe" if os.name == "nt" else "ffprobe"
        sibling = os.path.join(os.path.dirname(ffmpeg), exe)
        if os.path.isfile(sibling):
            return sibling
    return None


def load_cjk_font(size: int = 16):
    """按平台探测支持中文/西里尔字母的 TrueType 字体，失败时回退 Pillow 默认字体。"""
    from PIL import ImageFont

    font_candidates = [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for fp in font_candidates:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def parse_hex_color(hex_color: str) -> tuple[int, int, int]:
    """解析 #RGB 或 #RRGGBB 十六进制颜色为 (r, g, b)。"""
    hc = (hex_color or "").strip().lstrip("#")
    if len(hc) == 3:
        hc = "".join(ch * 2 for ch in hc)
    if len(hc) != 6:
        raise ValueError(f"非法十六进制颜色 '{hex_color}'（需为 #RGB 或 #RRGGBB）")
    try:
        return int(hc[0:2], 16), int(hc[2:4], 16), int(hc[4:6], 16)
    except ValueError as exc:
        raise ValueError(f"非法十六进制颜色 '{hex_color}': {exc}") from exc
