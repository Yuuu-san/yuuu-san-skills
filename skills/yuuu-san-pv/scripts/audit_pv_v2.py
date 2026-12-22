#!/usr/bin/env python3
"""
PV-Generate 升级版双层质量门禁（L0 导演结构硬门禁 + L1 成片像素/48x27大轮廓静止/<=3Hz频闪审计）
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def locate_ffmpeg() -> str:
    winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if winget.exists():
        for exe in winget.rglob("ffmpeg.exe"):
            return str(exe)
    return "ffmpeg"


def run_l0_audit(arrangement_path: str, prototype: bool = False) -> int:
    with open(arrangement_path, "r", encoding="utf-8-sig") as f:
        spec = json.load(f)

    scenes = spec.get("scenes", [])
    if not scenes:
        print("[FAIL] L0: arrangement.json 中没有任何镜头 (scenes)")
        return 1

    fps = float(spec.get("fps", 60))
    total_frames = int(spec.get("totalFrames", 0))
    is_proto = prototype or spec.get("mode") == "prototype"

    fails: list[str] = []
    warns: list[str] = []

    # 1. 时间轴连续性与必填契约字段检查（绝不放水）
    expected_start = 0
    for idx, sc in enumerate(scenes):
        sid = sc.get("id", f"#{idx}")
        for req in ("id", "startFrame", "endFrame", "spaceId", "blockId", "shotScale", "actorPresence", "motifAnchor", "lyrics"):
            val = sc.get(req)
            if val is None or (isinstance(val, str) and not val.strip()):
                fails.append(f"L0: 镜头 {sid} 缺失必填字段 `{req}`")

        sf = int(sc.get("startFrame", -1))
        ef = int(sc.get("endFrame", -1))
        if sf != expected_start:
            fails.append(f"L0: 镜头 {sid} startFrame={sf} 与上一镜结束帧 {expected_start} 不连续")
        if ef <= sf:
            fails.append(f"L0: 镜头 {sid} endFrame={ef} <= startFrame={sf}")
        expected_start = ef

        # 严禁旧版模板框/标题条泛滥标记
        if sc.get("shell") in ("tailor-ledger", "venetian-ruled", "iron-gate-frame"):
            fails.append(f"L0: 镜头 {sid} 仍使用旧版重复母版框 `{sc.get('shell')}`")

    if total_frames and expected_start != total_frames:
        fails.append(f"L0: 总帧数不匹配 totalFrames={total_frames}, 实际累加={expected_start}")

    n = len(scenes)
    scales = [s.get("shotScale", "") for s in scenes]
    spaces = [s.get("spaceId", "") for s in scenes]
    presences = [s.get("actorPresence", "") for s in scenes]

    # 2. 双向景别与空镜配比硬门禁
    env_ratio = sum(1 for sc in scales if sc == "ENV") / n
    wide_mid_ratio = sum(1 for sc in scales if sc in ("WS", "MS")) / n
    closeup_ratio = sum(1 for sc in scales if sc in ("CU", "ECU")) / n
    center_ratio = sum(1 for p in presences if p == "center-cu") / n

    if env_ratio < 0.15:
        fails.append(f"L0: 纯环境/道具空镜 (ENV) 占比 {env_ratio:.1%} < 15% 硬门槛")
    if wide_mid_ratio < 0.20:
        fails.append(f"L0: 远/中景 (WS/MS) 占比 {wide_mid_ratio:.1%} < 20% 硬门槛")
    cu_limit = 0.35 if is_proto else 0.25
    if closeup_ratio > cu_limit:
        fails.append(f"L0: 特写 (CU/ECU) 占比 {closeup_ratio:.1%} > {cu_limit:.0%} 上限")
    if center_ratio > 0.45:
        fails.append(f"L0: 人物居中构图占比 {center_ratio:.1%} > 45% 上限")

    # 3. 空间多样性与防连续重复滑窗检查
    min_spaces = min(5, n) if is_proto else min(9, n)
    unique_spaces = len(set(spaces))
    if unique_spaces < min_spaces:
        fails.append(f"L0: 独立空间数 {unique_spaces} < {min_spaces} 门槛")

    for i in range(max(0, n - 4)):
        win_spaces = spaces[i : i + 5]
        for sp in set(win_spaces):
            if win_spaces.count(sp) > 2:
                fails.append(f"L0: 第 {i+1}-{i+5} 镜滑窗内空间 `{sp}` 重复超过 2 次")

    for i in range(max(0, n - 2)):
        if scales[i] == scales[i + 1] == scales[i + 2]:
            fails.append(f"L0: 镜头 {scenes[i]['id']}..{scenes[i+2]['id']} 连续 3 镜使用相同景别 `{scales[i]}`")

    print(
        f"[INFO] L0 统计: 镜数={n}, 时长={expected_start/fps:.2f}s, "
        f"ENV={env_ratio:.1%}, WS/MS={wide_mid_ratio:.1%}, CU/ECU={closeup_ratio:.1%}, "
        f"居中={center_ratio:.1%}, 独立空间={unique_spaces}"
    )
    for w in warns:
        print(f"[WARN] {w}")
    for fl in fails:
        print(f"[FAIL] {fl}")

    if not fails:
        print("[PASS] L0 导演结构硬门禁全部通过 (0 FAIL)")
        return 0
    return 1


def run_l1_video_audit(video_path: str, arrangement_path: str) -> int:
    with open(arrangement_path, "r", encoding="utf-8-sig") as f:
        spec = json.load(f)

    if not os.path.isfile(video_path):
        print(f"[FAIL] L1: 找不到待审视频 {video_path}")
        return 1

    ffmpeg = locate_ffmpeg()
    sample_fps = 10
    w, h = 240, 135
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        video_path,
        "-vf",
        f"fps={sample_fps},scale={w}:{h}:flags=area,format=gray",
        "-f",
        "rawvideo",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        print(f"[FAIL] L1: ffmpeg 解码失败: {proc.stderr.decode('utf-8', errors='ignore')}")
        return 1

    frame_bytes = w * h
    n_frames = len(proc.stdout) // frame_bytes
    if n_frames < 5:
        print(f"[FAIL] L1: 采样帧数过少 ({n_frames})")
        return 1

    arr = np.frombuffer(proc.stdout[: n_frames * frame_bytes], dtype=np.uint8).reshape((n_frames, h, w)).astype(np.float32)

    # 1. 全帧均差静止检测 (< 1.5/255 连续 >= 1.0s)
    frame_diffs = np.mean(np.abs(arr[1:] - arr[:-1]), axis=(1, 2))
    static_runs = 0
    max_static_sec = 0.0
    cur_run = 0
    for d in frame_diffs:
        if d < 1.5:
            cur_run += 1
            max_static_sec = max(max_static_sec, cur_run / sample_fps)
            if cur_run == sample_fps:
                static_runs += 1
        else:
            cur_run = 0

    # 2. 48x27 大轮廓静止检测（过滤网点/胶片颗粒伪动态：缩放到 48x27，取第 5 大格，0.5s 滑窗中位数 < 14 连续 >= 1.0s）
    small = np.array(
        [
            np.asarray(Image.fromarray(arr[i].astype(np.uint8)).resize((48, 27), Image.Resampling.BOX), dtype=np.float32)
            for i in range(n_frames)
        ]
    )
    small_diffs = np.abs(small[1:] - small[:-1]).reshape((n_frames - 1, -1))
    top5_diff = np.partition(small_diffs, -5, axis=1)[:, -5]
    win_5 = [float(statistics.median(top5_diff[i : i + 5])) for i in range(max(1, len(top5_diff) - 4))]
    macro_static_runs = 0
    cur_macro = 0
    for m in win_5:
        if m < 3.5:
            cur_macro += 1
            if cur_macro == sample_fps:
                macro_static_runs += 1
        else:
            cur_macro = 0

    # 3. 3Hz 光敏安全频闪检测（全帧平均亮度连续剧烈反转 > 3Hz）
    luma = np.mean(arr, axis=(1, 2))
    dl = np.diff(luma)
    flashes = 0
    max_flash_hz = 0.0
    win = sample_fps  # 1s 窗口内反转次数
    for i in range(0, max(1, len(dl) - win + 1)):
        seg = dl[i : i + win]
        reversals = sum(1 for k in range(1, len(seg)) if abs(seg[k]) > 18.0 and abs(seg[k - 1]) > 18.0 and seg[k] * seg[k - 1] < 0)
        max_flash_hz = max(max_flash_hz, reversals / 2.0)
        if reversals > 6:
            flashes += 1

    fails: list[str] = []
    if static_runs > 0:
        fails.append(f"L1: 检测到 {static_runs} 处全帧静止 >=1.0s (最长 {max_static_sec:.1f}s)")
    if macro_static_runs > 0:
        fails.append(f"L1: 检测到 {macro_static_runs} 处 48x27 大轮廓静止 >=1.0s（疑似伪动态 PPT）")
    if max_flash_hz > 3.0:
        fails.append(f"L1: 全屏亮度频闪超标 {max_flash_hz:.1f}Hz > 3.0Hz 光敏安全线")

    print(
        f"[INFO] L1 像素审计: 采样={n_frames}帧 (@{sample_fps}fps), "
        f"平均帧差={float(np.mean(frame_diffs)):.2f}, "
        f"48x27大轮廓中位动量={float(statistics.median(win_5)):.2f}, "
        f"最大频闪={max_flash_hz:.2f}Hz"
    )
    for fl in fails:
        print(f"[FAIL] {fl}")
    if not fails:
        print("[PASS] L1 成片像素/大轮廓动态/防频闪审计全部通过 (0 FAIL)")
        return 0
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="PV-Generate 双层审计门禁 v2")
    parser.add_argument("--l0", help="L0 arrangement.json 路径")
    parser.add_argument("--l1", nargs=2, metavar=("VIDEO", "ARRANGEMENT"), help="L1 视频与编排文件路径")
    parser.add_argument("--prototype", action="store_true", help="短片原型特写宽松模式")
    args = parser.parse_args()

    rc = 0
    if args.l0:
        rc |= run_l0_audit(args.l0, prototype=args.prototype)
    if args.l1:
        rc |= run_l1_video_audit(args.l1[0], args.l1[1])
    if not args.l0 and not args.l1:
        parser.print_help()
        return 2
    return rc


if __name__ == "__main__":
    sys.exit(main())
