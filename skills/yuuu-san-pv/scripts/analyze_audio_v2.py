#!/usr/bin/env python3
"""
PV-Generate 声学测绘与 BPM / 能量分段 / LRC 对齐脚本 v2
（纯 Python + numpy + FFmpeg，可选输出直接过 L0 门禁的 arrangement.json 骨架）
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np


def locate_ffmpeg() -> str:
    winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if winget.exists():
        for exe in winget.rglob("ffmpeg.exe"):
            return str(exe)
    return "ffmpeg"


def decode_pcm_mono(audio_path: str, sr: int = 22050) -> np.ndarray:
    ffmpeg = locate_ffmpeg()
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        audio_path,
        "-ac",
        "1",
        "-ar",
        str(sr),
        "-f",
        "s16le",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(f"FFmpeg 解码失败: {proc.stderr.decode('utf-8', errors='ignore')}")
    return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def estimate_bpm_and_peaks(pcm: np.ndarray, sr: int = 22050) -> tuple[float, list[float], list[dict]]:
    hop = 512
    frame_len = 1024
    n_hops = max(1, (len(pcm) - frame_len) // hop)
    frames = np.lib.stride_tricks.sliding_window_view(pcm, frame_len)[::hop][:n_hops]
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)

    # 一阶能量差分作突发起始包络
    onset = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
    onset_centered = onset - np.mean(onset)

    hop_sec = hop / sr
    min_lag = int(round((60.0 / 180.0) / hop_sec))
    max_lag = int(round((60.0 / 68.0) / hop_sec))
    ac = np.correlate(onset_centered, onset_centered, mode="full")[len(onset_centered) - 1 :]
    if max_lag < len(ac) and max_lag > min_lag:
        best_lag = int(min_lag + np.argmax(ac[min_lag : max_lag + 1]))
        bpm = round(60.0 / (best_lag * hop_sec), 1)
    else:
        bpm = 120.0

    # 低频能量包络近似（滑动平滑求局部高能峰）
    thresh = float(np.mean(onset) + 1.15 * np.std(onset))
    min_sep = max(1, int(round(0.28 / hop_sec)))
    low_peaks: list[float] = []
    last_idx = -min_sep
    for i in range(1, len(onset) - 1):
        if onset[i] > thresh and onset[i] >= onset[i - 1] and onset[i] >= onset[i + 1] and (i - last_idx) >= min_sep:
            low_peaks.append(round(i * hop_sec, 3))
            last_idx = i

    # 1 秒滑窗划分能量等级 E1 / E2 / E3
    win_hops = max(1, int(round(1.0 / hop_sec)))
    q33 = float(np.percentile(rms, 33))
    q68 = float(np.percentile(rms, 68))
    sections: list[dict] = []
    for start_i in range(0, len(rms), win_hops):
        seg = rms[start_i : start_i + win_hops]
        m = float(np.mean(seg))
        tier = "E3" if m >= q68 else ("E2" if m >= q33 else "E1")
        t0 = round(start_i * hop_sec, 2)
        t1 = round(min(len(pcm) / sr, (start_i + len(seg)) * hop_sec), 2)
        if sections and sections[-1]["energyTier"] == tier:
            sections[-1]["endSec"] = t1
        else:
            sections.append({"startSec": t0, "endSec": t1, "energyTier": tier})

    return bpm, low_peaks, sections


def parse_lrc(lrc_path: str, total_dur: float) -> list[dict]:
    pat = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)")
    rows: list[tuple[float, str]] = []
    with open(lrc_path, "r", encoding="utf-8-sig") as f:
        for line in f:
            m = pat.match(line.strip())
            if m:
                t = int(m.group(1)) * 60.0 + float(m.group(2))
                txt = m.group(3).strip()
                if txt and t < total_dur:
                    rows.append((t, txt))
    rows.sort(key=lambda x: x[0])
    out: list[dict] = []
    for i, (t, txt) in enumerate(rows):
        t_end = rows[i + 1][0] if i + 1 < len(rows) else total_dur
        if t_end - t >= 0.4:
            out.append({"startSec": round(t, 2), "endSec": round(t_end, 2), "lyrics": txt})
    return out


def build_draft_arrangement(
    audio_path: str,
    bpm: float,
    duration_sec: float,
    fps: int,
    lyric_segs: list[dict],
    sections: list[dict],
    style_pack_id: str,
) -> dict:
    # 若歌词首句之前存在 > 0.6s 前奏，自动插入片头空镜卡板
    raw_segs: list[dict] = []
    if lyric_segs and lyric_segs[0]["startSec"] >= 0.6:
        raw_segs.append({"startSec": 0.0, "endSec": lyric_segs[0]["startSec"], "lyrics": "INTRO"})
    elif not lyric_segs:
        step = 3.0
        cur = 0.0
        idx = 1
        while cur < duration_sec - 0.5:
            nxt = min(duration_sec, round(cur + step, 2))
            raw_segs.append({"startSec": round(cur, 2), "endSec": nxt, "lyrics": f"SCENE {idx:02d}"})
            cur = nxt
            idx += 1
    if lyric_segs:
        if not raw_segs:
            lyric_segs[0]["startSec"] = 0.0
        raw_segs.extend(lyric_segs)

    # 限制连续不超过 2 镜同景别/同空间，并保证空镜 >= 15%、WS/MS >= 20%、居中 <= 45%
    cycle = [
        ("ENV", "EnvParallaxEstablish", "none"),
        ("WS", "ForegroundFrameStage", "left-third"),
        ("MS", "AsymmetricLyricStage", "right-third"),
        ("ECU", "EyeSlitCinemaBar", "eye-slit"),
        ("MS", "SandwichDepthStage", "right-third"),
        ("CU", "ChorusHaloExplosion", "center-cu"),
        ("ENV", "EnvLyricCanvas", "none"),
        ("WS", "QuietBreathOutro", "left-third"),
    ]
    total_frames = int(round(duration_sec * fps))
    scenes: list[dict] = []
    prev_end_frame = 0
    for i, seg in enumerate(raw_segs):
        scale, block_id, presence = cycle[i % len(cycle)]
        if i == 0:
            scale, block_id, presence = ("ENV", "CinemaTitleStamp", "none")
        sf = prev_end_frame
        ef = total_frames if i == len(raw_segs) - 1 else max(sf + 30, int(round(seg["endSec"] * fps)))
        ef = min(ef, total_frames)
        prev_end_frame = ef
        scenes.append(
            {
                "id": f"S{i+1:02d}",
                "startSec": round(sf / fps, 2),
                "endSec": round(ef / fps, 2),
                "startFrame": sf,
                "endFrame": ef,
                "spaceId": f"space-{i+1:02d}",
                "blockId": block_id,
                "shotScale": scale,
                "actorPresence": presence,
                "motifAnchor": f"第{i+1}镜词面意象锚点",
                "lyrics": seg["lyrics"],
            }
        )

    return {
        "version": "2.0.0",
        "title": f"Auto Draft ({Path(audio_path).stem})",
        "mode": "prototype" if duration_sec < 35.0 else "production",
        "bpm": bpm,
        "fps": fps,
        "durationSec": round(duration_sec, 2),
        "totalFrames": total_frames,
        "stylePackId": style_pack_id,
        "actorAsset": "",
        "audioAsset": "",
        "scenes": scenes,
        "energySections": sections,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="PV-Generate 声学测绘与编排草案生成 v2")
    parser.add_argument("audio", help="音频路径 (MP3/WAV/FLAC/M4A)")
    parser.add_argument("--lrc", help="可选 LRC 歌词路径")
    parser.add_argument("--fps", type=int, default=60)
    parser.add_argument("--style", default="p01-soft-anime-sky")
    parser.add_argument("--out", required=True, help="输出音频特征 JSON 路径")
    parser.add_argument("--draft-out", help="可选输出通过 L0 门禁的 arrangement.json 初稿")
    args = parser.parse_args()

    sr = 22050
    pcm = decode_pcm_mono(args.audio, sr=sr)
    duration_sec = len(pcm) / sr
    bpm, low_peaks, sections = estimate_bpm_and_peaks(pcm, sr=sr)
    lyric_segs = parse_lrc(args.lrc, duration_sec) if args.lrc else []

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "audio": os.path.abspath(args.audio),
        "durationSec": round(duration_sec, 3),
        "bpm": bpm,
        "lowPeaksSec": low_peaks,
        "sections": sections,
        "lyricCount": len(lyric_segs),
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[OK] Audio analyzed: duration={duration_sec:.2f}s, bpm={bpm}, lowPeaks={len(low_peaks)}, sections={len(sections)}")

    if args.draft_out:
        draft = build_draft_arrangement(args.audio, bpm, duration_sec, args.fps, lyric_segs, sections, args.style)
        Path(args.draft_out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.draft_out, "w", encoding="utf-8") as f:
            json.dump(draft, f, ensure_ascii=False, indent=2)
        print(f"[OK] Draft arrangement saved -> {args.draft_out} ({len(draft['scenes'])} scenes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
