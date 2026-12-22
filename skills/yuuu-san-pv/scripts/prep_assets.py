#!/usr/bin/env python3
"""
《雨伞pv》演员立绘批处理脚本（依赖：numpy + Pillow）：
1. 保护已有透明通道的 PNG（边界透明像素 >=50% 时默认跳过二次抠图，防止深色边缘被误删）；
2. 兼容 16-bit 灰度（I;16）、浮点（F）、调色板（P）等模式并执行四边连通域洪泛抠图与去溢色；
3. 提取透明底工程蓝图线稿（blueprint/）与高反差剪影（silhouette/）；
4. 拼合带棋盘格底与系统 CJK 字体的 contact_sheet.png 联络表供闸门 2 审片验收。
"""

import argparse
import os
import sys
from collections import Counter, deque
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.dont_write_bytecode = True
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from _common import load_cjk_font, parse_hex_color  # noqa: E402

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def normalize_to_rgba(im: Image.Image) -> Image.Image:
    """安全将任意模式（含 I;16 / I / F / P / LA / CMYK）转为 8-bit RGBA。"""
    if im.mode.startswith("I") or im.mode == "F":
        arr = np.array(im, dtype=np.float32)
        mx = float(np.max(arr)) if arr.size else 0.0
        if mx > 255.0:
            scale = 65535.0 if mx <= 65535.0 else mx
            arr = arr * (255.0 / scale)
        u8 = np.clip(arr, 0.0, 255.0).astype(np.uint8)
        return Image.fromarray(u8, mode="L").convert("RGBA")
    return im.convert("RGBA")


def has_transparent_border(arr: np.ndarray) -> bool:
    """检测图像四条边框像素中透明像素（alpha < 16）占比是否 >= 50%。"""
    alpha = arr[:, :, 3]
    h, w = alpha.shape
    if h == 0 or w == 0:
        return False
    border = np.concatenate(
        [alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]]
    )
    return float(np.mean(border < 16)) >= 0.50


def detect_bg_color(arr: np.ndarray, mode: str) -> np.ndarray:
    """采样四角像素决定待抠背景色。"""
    if mode == "white":
        return np.array([255.0, 255.0, 255.0], dtype=np.float32)
    if mode == "black":
        return np.array([0.0, 0.0, 0.0], dtype=np.float32)

    h, w, _ = arr.shape
    pad = max(1, min(6, h // 40, w // 40))
    corners = np.concatenate(
        [
            arr[:pad, :pad, :3].reshape(-1, 3),
            arr[:pad, -pad:, :3].reshape(-1, 3),
            arr[-pad:, :pad, :3].reshape(-1, 3),
            arr[-pad:, -pad:, :3].reshape(-1, 3),
        ],
        axis=0,
    )
    return np.median(corners.astype(np.float32), axis=0)


def edge_flood_cutout(
    img: Image.Image, bg_mode: str, tolerance: float, force_cutout: bool = False
) -> tuple[Image.Image, bool]:
    """
    从图像四边向外连通洪泛移除纯色背景，返回 (RGBA 图像, 是否实际执行了抠图)。
    对已有透明背景图（非 force_cutout）原样保护，不毁坏边缘发丝与半透明抗锯齿。
    """
    rgba = normalize_to_rgba(img)
    arr = np.array(rgba, dtype=np.uint8)

    if not force_cutout and has_transparent_border(arr):
        return rgba, False

    h, w, _ = arr.shape
    rgb = arr[:, :, :3].astype(np.float32)
    bg = detect_bg_color(arr, bg_mode)

    dist = np.sqrt(np.sum((rgb - bg) ** 2, axis=2))
    candidate = dist <= tolerance

    bg_mask = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    for x in range(w):
        if candidate[0, x] and not bg_mask[0, x]:
            bg_mask[0, x] = True
            q.append((0, x))
        if candidate[h - 1, x] and not bg_mask[h - 1, x]:
            bg_mask[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(1, h - 1):
        if candidate[y, 0] and not bg_mask[y, 0]:
            bg_mask[y, 0] = True
            q.append((y, 0))
        if candidate[y, w - 1] and not bg_mask[y, w - 1]:
            bg_mask[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        if cy > 0 and candidate[cy - 1, cx] and not bg_mask[cy - 1, cx]:
            bg_mask[cy - 1, cx] = True
            q.append((cy - 1, cx))
        if cy + 1 < h and candidate[cy + 1, cx] and not bg_mask[cy + 1, cx]:
            bg_mask[cy + 1, cx] = True
            q.append((cy + 1, cx))
        if cx > 0 and candidate[cy, cx - 1] and not bg_mask[cy, cx - 1]:
            bg_mask[cy, cx - 1] = True
            q.append((cy, cx - 1))
        if cx + 1 < w and candidate[cy, cx + 1] and not bg_mask[cy, cx + 1]:
            bg_mask[cy, cx + 1] = True
            q.append((cy, cx + 1))

    alpha = arr[:, :, 3].astype(np.float32)
    alpha[bg_mask] = 0.0

    alpha_img = Image.fromarray(alpha.astype(np.uint8), mode="L")
    alpha_soft = np.array(alpha_img.filter(ImageFilter.GaussianBlur(radius=0.7)), dtype=np.float32)
    alpha_final = np.where(
        bg_mask, 0.0, np.minimum(alpha, np.where(alpha_soft < 245, alpha_soft, 255.0))
    )

    edge_band = (~bg_mask) & (alpha_final > 0) & (alpha_final < 240)
    if np.any(edge_band):
        a_norm = np.clip(alpha_final[edge_band] / 255.0, 0.25, 1.0)[:, None]
        recovered = (rgb[edge_band] - bg * (1.0 - a_norm)) / a_norm
        rgb[edge_band] = np.clip(recovered, 0.0, 255.0)

    out = np.zeros_like(arr)
    out[:, :, :3] = rgb.astype(np.uint8)
    out[:, :, 3] = np.clip(alpha_final, 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGBA"), True


def make_blueprint(cutout_img: Image.Image, hex_color: str) -> Image.Image:
    """从透明正片提取 Sobel + Alpha 外轮廓边缘，生成透明底蓝图线稿。"""
    r, g, b = parse_hex_color(hex_color)
    arr = np.array(cutout_img.convert("RGBA"), dtype=np.float32)
    alpha = arr[:, :, 3]
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    p = np.pad(lum, 1, mode="edge")
    gx = (
        -p[:-2, :-2] + p[:-2, 2:]
        - 2.0 * p[1:-1, :-2] + 2.0 * p[1:-1, 2:]
        - p[2:, :-2] + p[2:, 2:]
    )
    gy = (
        -p[:-2, :-2] - 2.0 * p[:-2, 1:-1] - p[:-2, 2:]
        + p[2:, :-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:]
    )
    mag = np.sqrt(gx * gx + gy * gy)

    ap = np.pad(alpha, 1, mode="constant")
    agx = ap[1:-1, 2:] - ap[1:-1, :-2]
    agy = ap[2:, 1:-1] - ap[:-2, 1:-1]
    amag = np.sqrt(agx * agx + agy * agy)

    combined = np.maximum(mag * 1.45, amag * 1.1)
    line_alpha = np.clip((combined - 26.0) * 2.2, 0.0, 255.0)
    line_alpha = np.where(alpha > 12, line_alpha, np.minimum(line_alpha, amag))

    out = np.zeros((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
    out[:, :, 0] = r
    out[:, :, 1] = g
    out[:, :, 2] = b
    out[:, :, 3] = line_alpha.astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def make_silhouette(cutout_img: Image.Image, hex_color: str) -> Image.Image:
    """生成高反差纯色剪影 PNG。"""
    r, g, b = parse_hex_color(hex_color)
    arr = np.array(cutout_img.convert("RGBA"), dtype=np.uint8)
    out = np.zeros_like(arr)
    out[:, :, 0] = r
    out[:, :, 1] = g
    out[:, :, 2] = b
    out[:, :, 3] = arr[:, :, 3]
    return Image.fromarray(out, mode="RGBA")


def build_contact_sheet(items: list[tuple[str, Image.Image]], out_path: str, cols: int = 4) -> None:
    """生成带棋盘格预览底与 CJK 字体标签的联络表。"""
    if not items:
        return
    cell_w, cell_h = 384, 240
    header_h = 30
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (18, 22, 28))
    draw = ImageDraw.Draw(sheet)
    font = load_cjk_font(15)

    checker = Image.new("RGB", (cell_w, cell_h - header_h), (26, 30, 38))
    cdraw = ImageDraw.Draw(checker)
    sq = 16
    for cy in range(0, cell_h - header_h, sq):
        for cx in range(0, cell_w, sq):
            if ((cx // sq) + (cy // sq)) % 2 == 0:
                cdraw.rectangle([cx, cy, cx + sq - 1, cy + sq - 1], fill=(38, 43, 52))

    for idx, (label, img) in enumerate(items):
        r = idx // cols
        c = idx % cols
        x0, y0 = c * cell_w, r * cell_h
        sheet.paste(checker, (x0, y0 + header_h))

        thumb = img.copy()
        thumb.thumbnail((cell_w - 16, cell_h - header_h - 12), Image.Resampling.LANCZOS)
        tx = x0 + (cell_w - thumb.width) // 2
        ty = y0 + header_h + (cell_h - header_h - thumb.height) // 2
        sheet.paste(thumb, (tx, ty), thumb)

        draw.rectangle([x0, y0, x0 + cell_w - 1, y0 + header_h - 1], fill=(10, 12, 16))
        draw.rectangle([x0, y0, x0 + cell_w - 1, y0 + cell_h - 1], outline=(58, 66, 80), width=1)
        draw.text((x0 + 8, y0 + 6), label[:42], fill=(235, 240, 245), font=font)

    sheet.save(out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="批量立绘抠透明背景、生成蓝图线稿/剪影变体与联络表。")
    parser.add_argument("--input", required=True, help="原始立绘输入目录或单张图片路径")
    parser.add_argument("--output", required=True, help="预处理后资产输出目录")
    parser.add_argument("--bg", default="auto", choices=["auto", "white", "black"], help="待抠背景色模式（默认 auto）")
    parser.add_argument("--tolerance", type=float, default=28.0, help="颜色容差 0~255（默认 28）")
    parser.add_argument("--force-cutout", action="store_true", help="强制对已有透明底 PNG 重新执行背景洪泛抠图")
    parser.add_argument("--bp-color", default="#24E8DB", help="蓝图线稿线条十六进制颜色（默认 #24E8DB）")
    parser.add_argument("--sil-color", default="#0A0B0E", help="剪影十六进制颜色（默认 #0A0B0E）")
    parser.add_argument("--all", action="store_true", help="同时生成 cutout、blueprint、silhouette 与 contact_sheet.png")
    parser.add_argument("--blueprint", action="store_true", help="生成 blueprint/ 线稿变体")
    parser.add_argument("--silhouette", action="store_true", help="生成 silhouette/ 剪影变体")
    parser.add_argument("--sheet", action="store_true", help="生成 contact_sheet.png")
    args = parser.parse_args()

    # 入口先行校验颜色格式
    try:
        parse_hex_color(args.bp_color)
        parse_hex_color(args.sil_color)
    except ValueError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        sys.exit(2)

    os.makedirs(args.output, exist_ok=True)
    do_bp = args.all or args.blueprint
    do_sil = args.all or args.silhouette
    do_sheet = args.all or args.sheet

    if do_bp:
        os.makedirs(os.path.join(args.output, "blueprint"), exist_ok=True)
    if do_sil:
        os.makedirs(os.path.join(args.output, "silhouette"), exist_ok=True)

    if os.path.isfile(args.input):
        files = [args.input]
    elif os.path.isdir(args.input):
        files = sorted(
            os.path.join(args.input, fn)
            for fn in os.listdir(args.input)
            if os.path.splitext(fn)[1].lower() in IMAGE_EXTS
        )
    else:
        print(f"错误: 输入路径不存在 '{args.input}'", file=sys.stderr)
        sys.exit(1)

    if not files:
        print(f"错误: '{args.input}' 中未找到支持的图片文件", file=sys.stderr)
        sys.exit(1)

    # 检测同名不同后缀或 Windows 大小写冲突（例如同时存在 hero.jpg/hero.png 或 Actor.jpg/actor.png）
    stem_counts = Counter(os.path.normcase(os.path.splitext(os.path.basename(p))[0]) for p in files)

    sheet_items: list[tuple[str, Image.Image]] = []
    for path in files:
        base = os.path.basename(path)
        raw_stem, raw_ext = os.path.splitext(base)
        out_stem = (
            f"{raw_stem}_{raw_ext.lstrip('.').lower()}"
            if stem_counts[os.path.normcase(raw_stem)] > 1
            else raw_stem
        )
        cut_path = os.path.join(args.output, f"{out_stem}.png")

        if os.path.exists(cut_path) and os.path.samefile(path, cut_path):
            print(f"错误: 输出路径与输入原文件相同，禁止原地覆盖 '{cut_path}'", file=sys.stderr)
            sys.exit(2)

        with Image.open(path) as im:
            cutout, did_cut = edge_flood_cutout(im, args.bg, args.tolerance, args.force_cutout)

        alpha_arr = np.array(cutout)[:, :, 3]
        opaque_ratio = float(np.mean(alpha_arr >= 16)) if alpha_arr.size else 0.0
        if opaque_ratio < 0.005:
            print(
                f"[WARN] '{base}' 处理后非透明主体像素仅占 {opaque_ratio*100:.2f}%（疑似整图被抠空，请检查 --tolerance 或底色）",
                file=sys.stderr,
            )

        cutout.save(cut_path)
        sheet_items.append((f"{out_stem}.png", cutout))

        if do_bp:
            bp = make_blueprint(cutout, args.bp_color)
            bp.save(os.path.join(args.output, "blueprint", f"{out_stem}_bp.png"))
            sheet_items.append((f"{out_stem}_bp.png", bp))
        if do_sil:
            sil = make_silhouette(cutout, args.sil_color)
            sil.save(os.path.join(args.output, "silhouette", f"{out_stem}_sil.png"))
            sheet_items.append((f"{out_stem}_sil.png", sil))

        mode_note = "抠透明底" if did_cut else "保留原透明通道"
        print(f"已处理 ({mode_note}): {out_stem}.png")

    if do_sheet:
        sheet_path = os.path.join(args.output, "contact_sheet.png")
        build_contact_sheet(sheet_items, sheet_path)
        print(f"联络表已生成 ({len(sheet_items)} 格): {sheet_path}")


if __name__ == "__main__":
    main()
