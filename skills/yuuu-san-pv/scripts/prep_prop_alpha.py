#!/usr/bin/env python3
"""
纯色幕透明道具抠图工具（Oklab 色距 + 去绿溢色 despill + 边缘 RGB 外扩 8px 防缩放黑/白边）
"""
from __future__ import annotations

import argparse
import sys
import numpy as np
from PIL import Image


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def rgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    lin = srgb_to_linear(np.clip(rgb, 0.0, 1.0))
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    l = np.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = np.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = np.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    b2 = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return np.stack([L, a, b2], axis=-1)


def bleed_rgb_edges(rgba: np.ndarray, radius: int = 8) -> np.ndarray:
    """向透明边界外扩有效像素 RGB，避免双线性缩放产生黑边或白边"""
    out = rgba.copy()
    rgb = out[..., :3].copy()
    valid = out[..., 3] > 28
    for _ in range(radius):
        pad_v = np.pad(valid, 1, mode="constant", constant_values=False)
        pad_rgb = np.pad(rgb, ((1, 1), (1, 1), (0, 0)), mode="edge")
        acc = np.zeros_like(rgb, dtype=np.float32)
        cnt = np.zeros(valid.shape, dtype=np.float32)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nv = pad_v[1 + dy : 1 + dy + valid.shape[0], 1 + dx : 1 + dx + valid.shape[1]]
            nrgb = pad_rgb[1 + dy : 1 + dy + valid.shape[0], 1 + dx : 1 + dx + valid.shape[1]]
            mask = nv & (~valid)
            acc[mask] += nrgb[mask]
            cnt[mask] += 1.0
        fill = cnt > 0
        if not np.any(fill):
            break
        rgb[fill] = (acc[fill] / cnt[fill, None]).astype(np.uint8)
        valid |= fill
    out[..., :3] = rgb
    return out


def key_prop(input_path: str, output_path: str, low: float = 0.14, high: float = 0.27, mode: str = "green") -> None:
    im = Image.open(input_path).convert("RGBA")
    arr = np.asarray(im)
    rgb = arr[..., :3].astype(np.float32) / 255.0

    if mode == "green":
        # 优先选取高绿通道像素的中位数作为参考色（适配四角存在前景物体的情况）
        green_mask = (rgb[..., 1] > 0.55) & (rgb[..., 1] - np.maximum(rgb[..., 0], rgb[..., 2]) > 0.25)
        if np.any(green_mask):
            bg_rgb = np.median(rgb[green_mask], axis=0)
        else:
            bg_rgb = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    else:
        corners = np.concatenate(
            [
                rgb[:16, :16].reshape(-1, 3),
                rgb[:16, -16:].reshape(-1, 3),
                rgb[-16:, :16].reshape(-1, 3),
                rgb[-16:, -16:].reshape(-1, 3),
            ],
            axis=0,
        )
        bg_rgb = np.median(corners, axis=0)

    lab = rgb_to_oklab(rgb)
    bg_lab = rgb_to_oklab(bg_rgb.reshape(1, 1, 3))[0, 0]
    dist = np.linalg.norm(lab - bg_lab, axis=-1)

    alpha = np.clip((dist - low) / max(1e-5, high - low), 0.0, 1.0)
    # 针对绿色幕做额外绿度抑制（若像素仍明显呈亮绿色则强制压低 alpha 并在半透明带去绿溢色）
    if mode == "green":
        green_excess = rgb[..., 1] - np.maximum(rgb[..., 0], rgb[..., 2])
        alpha = np.where(green_excess > 0.14, np.minimum(alpha, np.clip(1.0 - (green_excess - 0.14) / 0.14, 0.0, 1.0)), alpha)

    rgba = arr.copy()
    rgba[..., 3] = (alpha * 255.0).astype(np.uint8)

    if mode == "green":
        edge = (rgba[..., 3] > 0) & (rgba[..., 3] < 245)
        r = rgb[..., 0]
        g = rgb[..., 1]
        b = rgb[..., 2]
        despilled_g = np.minimum(g, 0.5 * (r + b) + 0.06)
        rgb_clean = rgb.copy()
        rgb_clean[edge, 1] = despilled_g[edge]
        rgba[..., :3] = np.clip(rgb_clean * 255.0, 0, 255).astype(np.uint8)

    rgba = bleed_rgb_edges(rgba, radius=8)
    Image.fromarray(rgba, mode="RGBA").save(output_path)
    opaque_pct = float(np.mean(rgba[..., 3] > 20))
    print(f"[OK] Saved keyed prop -> {output_path} (visible={opaque_pct:.1%})")


def main() -> int:
    parser = argparse.ArgumentParser(description="纯色幕透明道具抠图工具")
    parser.add_argument("input", help="输入图片路径")
    parser.add_argument("output", help="输出透明 PNG 路径")
    parser.add_argument("--low", type=float, default=0.14)
    parser.add_argument("--high", type=float, default=0.27)
    parser.add_argument("--mode", choices=["green", "corners"], default="green")
    args = parser.parse_args()
    key_prop(args.input, args.output, low=args.low, high=args.high, mode=args.mode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
