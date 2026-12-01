#!/usr/bin/env python3
"""
《雨伞PV》演员立绘批处理脚本：
1. 基于四边连通域洪泛算法将纯色底（纯白/纯黑/自动采样）立绘抠为透明 PNG（不误伤人物内部同色块）；
2. 自动消除边缘背景溢色；
3. 自动提取透明底工程蓝图线稿（blueprint/）与高反差剪影（silhouette/）；
4. 拼合带棋盘格透明预览底的 contact_sheet.png 联络表供闸门 2 审片验收。
"""

import argparse
import os
import sys
from collections import deque
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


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


def edge_flood_cutout(img: Image.Image, bg_mode: str, tolerance: float) -> Image.Image:
    """从图像四边边界向外连通洪泛移除背景，并平滑边缘羽化。"""
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    h, w, _ = arr.shape
    rgb = arr[:, :, :3].astype(np.float32)
    bg = detect_bg_color(arr, bg_mode)

    # 欧氏颜色距离图
    dist = np.sqrt(np.sum((rgb - bg) ** 2, axis=2))
    candidate = dist <= tolerance

    # 若原图已有显著透明区域则叠加保留
    bg_mask = np.zeros((h, w), dtype=bool)
    q = deque()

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

    # 边缘轻柔羽化 + 去溢色（仅作用于贴近被抠区域的外轮廓边缘像素）
    alpha_img = Image.fromarray(alpha.astype(np.uint8), mode="L")
    alpha_soft = np.array(alpha_img.filter(ImageFilter.GaussianBlur(radius=0.7)), dtype=np.float32)
    # 保证内部实体像素不降透明度，只羽化 0..255 过渡边缘
    alpha_final = np.where(bg_mask, 0.0, np.minimum(alpha, np.where(alpha_soft < 245, alpha_soft, 255.0)))

    # 简单去溢色：半透明边缘像素轻微拉离背景底色
    edge_band = (~bg_mask) & (alpha_final > 0) & (alpha_final < 240)
    if np.any(edge_band):
        a_norm = np.clip(alpha_final[edge_band] / 255.0, 0.25, 1.0)[:, None]
        recovered = (rgb[edge_band] - bg * (1.0 - a_norm)) / a_norm
        rgb[edge_band] = np.clip(recovered, 0.0, 255.0)

    out = np.zeros_like(arr)
    out[:, :, :3] = rgb.astype(np.uint8)
    out[:, :, 3] = np.clip(alpha_final, 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def make_blueprint(cutout_img: Image.Image, hex_color: str) -> Image.Image:
    """从透明正片提取高清晰 Sobel 边缘，生成透明底蓝图线稿。"""
    arr = np.array(cutout_img.convert("RGBA"), dtype=np.float32)
    alpha = arr[:, :, 3]
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    # Sobel 3x3 算子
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
    # 叠加 Alpha 外轮廓边缘，确保白色服装边界同样清晰成线
    ap = np.pad(alpha, 1, mode="constant")
    agx = ap[1:-1, 2:] - ap[1:-1, :-2]
    agy = ap[2:, 1:-1] - ap[:-2, 1:-1]
    amag = np.sqrt(agx * agx + agy * agy)

    combined = np.maximum(mag * 1.45, amag * 1.1)
    line_alpha = np.clip((combined - 26.0) * 2.2, 0.0, 255.0)
    line_alpha = np.where(alpha > 12, line_alpha, np.minimum(line_alpha, amag))

    hc = hex_color.lstrip("#")
    r, g, b = int(hc[0:2], 16), int(hc[2:4], 16), int(hc[4:6], 16)
    out = np.zeros((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
    out[:, :, 0] = r
    out[:, :, 1] = g
    out[:, :, 2] = b
    out[:, :, 3] = line_alpha.astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def make_silhouette(cutout_img: Image.Image, hex_color: str) -> Image.Image:
    """生成高反差纯色剪影 PNG。"""
    arr = np.array(cutout_img.convert("RGBA"), dtype=np.uint8)
    hc = hex_color.lstrip("#")
    r, g, b = int(hc[0:2], 16), int(hc[2:4], 16), int(hc[4:6], 16)
    out = np.zeros_like(arr)
    out[:, :, 0] = r
    out[:, :, 1] = g
    out[:, :, 2] = b
    out[:, :, 3] = arr[:, :, 3]
    return Image.fromarray(out, mode="RGBA")


def build_contact_sheet(items: list[tuple[str, Image.Image]], out_path: str, cols: int = 4) -> None:
    """生成带棋盘格底的联络表预览图，便于直接核查透明边缘。"""
    if not items:
        return
    cell_w, cell_h = 384, 240
    header_h = 26
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (18, 22, 28))
    draw = ImageDraw.Draw(sheet)

    # 预制棋盘格单元底纹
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
        draw.text((x0 + 8, y0 + 6), label[:44], fill=(235, 240, 245))

    sheet.save(out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="批量立绘抠透明背景、生成蓝图线稿/剪影变体与联络表。")
    parser.add_argument("--input", required=True, help="原始立绘输入目录或单张图片路径")
    parser.add_argument("--output", required=True, help="预处理后资产输出目录")
    parser.add_argument("--bg", default="auto", choices=["auto", "white", "black"], help="待抠背景色模式（默认 auto）")
    parser.add_argument("--tolerance", type=float, default=28.0, help="颜色容差 0~255（默认 28）")
    parser.add_argument("--bp-color", default="#24E8DB", help="蓝图线稿线条十六进制颜色（默认 #24E8DB）")
    parser.add_argument("--sil-color", default="#0A0B0E", help="剪影十六进制颜色（默认 #0A0B0E）")
    parser.add_argument("--all", action="store_true", help="同时生成 cutout、blueprint、silhouette 与 contact_sheet.png")
    parser.add_argument("--blueprint", action="store_true", help="生成 blueprint/ 线稿变体")
    parser.add_argument("--silhouette", action="store_true", help="生成 silhouette/ 剪影变体")
    parser.add_argument("--sheet", action="store_true", help="生成 contact_sheet.png")
    args = parser.parse_args()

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

    sheet_items = []
    for path in files:
        stem = os.path.splitext(os.path.basename(path))[0]
        with Image.open(path) as im:
            cutout = edge_flood_cutout(im, args.bg, args.tolerance)
        cut_path = os.path.join(args.output, f"{stem}.png")
        cutout.save(cut_path)
        sheet_items.append((f"{stem}.png", cutout))

        if do_bp:
            bp = make_blueprint(cutout, args.bp_color)
            bp.save(os.path.join(args.output, "blueprint", f"{stem}_bp.png"))
            sheet_items.append((f"{stem}_bp.png", bp))
        if do_sil:
            sil = make_silhouette(cutout, args.sil_color)
            sil.save(os.path.join(args.output, "silhouette", f"{stem}_sil.png"))

        print(f"已处理: {stem}.png")

    if do_sheet:
        sheet_path = os.path.join(args.output, "contact_sheet.png")
        build_contact_sheet(sheet_items, sheet_path)
        print(f"联络表已生成: {sheet_path}")


if __name__ == "__main__":
    main()
