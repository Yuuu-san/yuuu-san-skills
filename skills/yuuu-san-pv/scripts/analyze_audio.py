#!/usr/bin/env python3
"""
《雨伞PV》音频分频能量、低频鼓点瞬态、人声中频激活区间与静默断拍探测脚本。
仅依赖 Python 标准库与 numpy，自动探测本机与 Windows WinGet 安装路径下的 ffmpeg。
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import wave
import numpy as np


def find_ffmpeg() -> str | None:
    """依次探测 PATH、环境变量与常见 Windows 安装目录下的 ffmpeg 可执行文件。"""
    env_bin = os.environ.get("FFMPEG_EXE")
    if env_bin and os.path.isfile(env_bin):
        return env_bin

    in_path = shutil.which("ffmpeg")
    if in_path:
        return in_path

    candidates: list[str] = []
    local_app = os.environ.get("LOCALAPPDATA", "")
    user_profile = os.environ.get("USERPROFILE", "")
    if local_app:
        candidates.extend(
            glob.glob(
                os.path.join(
                    local_app,
                    "Microsoft",
                    "WinGet",
                    "Packages",
                    "Gyan.FFmpeg*",
                    "*",
                    "bin",
                    "ffmpeg.exe",
                )
            )
        )
        candidates.extend(
            glob.glob(os.path.join(local_app, "Programs", "ffmpeg*", "bin", "ffmpeg.exe"))
        )
    if user_profile:
        candidates.append(os.path.join(user_profile, "scoop", "shims", "ffmpeg.exe"))
    candidates.extend(
        [
            r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
            r"C:\ffmpeg\bin\ffmpeg.exe",
        ]
    )

    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def read_wav_mono(path: str) -> tuple[np.ndarray, int]:
    """读取 PCM WAV 文件并归一化为单声道 float32 (-1.0 ~ 1.0)。"""
    with wave.open(path, "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)

    if sampwidth == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 3:
        arr = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        b0 = arr[:, 0].astype(np.int32)
        b1 = arr[:, 1].astype(np.int32) << 8
        b2 = arr[:, 2].astype(np.int32) << 16
        signed = b0 | b1 | b2
        signed = np.where(signed >= 0x800000, signed - 0x1000000, signed)
        data = signed.astype(np.float32) / 8388608.0
    elif sampwidth == 4:
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"不支持的 WAV 采样位深: {sampwidth * 8}-bit")

    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, framerate


def load_audio_with_fallback(path: str) -> tuple[np.ndarray, int, str | None]:
    """读取 WAV；若为 MP3/M4A/FLAC 等格式则自动探测 ffmpeg 临时转码读取。"""
    ext = os.path.splitext(path)[1].lower()
    ffmpeg = find_ffmpeg()
    if ext == ".wav":
        samples, sr = read_wav_mono(path)
        return samples, sr, ffmpeg

    if not ffmpeg:
        print(
            f"错误: '{os.path.basename(path)}' 不是标准 PCM WAV 文件，且本机未检测到 ffmpeg。\n"
            "请安装 ffmpeg（或将 ffmpeg.exe 路径放入环境变量 FFMPEG_EXE），或先转为 16-bit PCM .wav 后重试。",
            file=sys.stderr,
        )
        sys.exit(2)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_wav = tmp.name
    try:
        cmd = [ffmpeg, "-y", "-v", "error", "-i", path, "-ac", "1", "-ar", "44100", "-sample_fmt", "s16", tmp_wav]
        subprocess.run(cmd, check=True)
        samples, sr = read_wav_mono(tmp_wav)
        return samples, sr, ffmpeg
    finally:
        if os.path.exists(tmp_wav):
            os.remove(tmp_wav)


def _pick_flux_peaks(curve: np.ndarray, norm_rms: np.ndarray, hop_sec: float, fps: int, min_gap_sec: float, mult: float) -> list[dict]:
    """一阶正半波能量差分峰值拾取。"""
    flux = np.zeros_like(curve)
    flux[1:] = np.maximum(0.0, curve[1:] - curve[:-1])

    min_gap_hops = max(1, int(round(min_gap_sec / hop_sec)))
    local_win = 25
    peaks = []
    last_idx = -min_gap_hops

    for i in range(1, len(flux) - 1):
        if flux[i] < flux[i - 1] or flux[i] < flux[i + 1]:
            continue
        lo = max(0, i - local_win)
        hi = min(len(flux), i + local_win + 1)
        local_mean = float(np.mean(flux[lo:hi]))
        threshold = max(0.032, local_mean * mult)
        if flux[i] >= threshold and (i - last_idx) >= min_gap_hops:
            t_sec = i * hop_sec
            peaks.append(
                {
                    "timeSec": round(t_sec, 3),
                    "frame": int(round(t_sec * fps)),
                    "strength": round(float(flux[i]), 3),
                    "energy": round(float(norm_rms[i]), 3),
                }
            )
            last_idx = i
    return peaks


def analyze_events(samples: np.ndarray, sr: int, fps: int, min_gap_sec: float) -> dict:
    """计算全频 RMS、低频鼓点、人声中频激活区间、高频瞬态与静默断拍。"""
    duration_sec = len(samples) / float(sr)
    hop_sec = 0.010  # 10ms 时间精度
    hop = max(1, int(sr * hop_sec))
    win = max(hop, int(sr * 0.032))  # 32ms 窗兼顾低频分辨率

    n_hops = max(1, (len(samples) - win) // hop + 1)
    # 批量构建滑动窗索引做向量化 FFT，速度更快
    idx0 = np.arange(n_hops)[:, None] * hop + np.arange(win)[None, :]
    frames = samples[idx0]
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12).astype(np.float32)

    hann = np.hanning(win).astype(np.float32)
    spec = np.abs(np.fft.rfft(frames * hann, axis=1))
    freqs = np.fft.rfftfreq(win, d=1.0 / sr)

    low_mask = (freqs >= 20.0) & (freqs <= 160.0)
    vocal_mask = (freqs >= 300.0) & (freqs <= 3400.0)
    high_mask = freqs > 3400.0

    def band_curve(mask: np.ndarray) -> np.ndarray:
        if not np.any(mask):
            return np.zeros(n_hops, dtype=np.float32)
        c = np.sqrt(np.mean(spec[:, mask] ** 2, axis=1) + 1e-12).astype(np.float32)
        mx = float(np.max(c))
        return c / mx if mx > 0 else c

    max_rms = float(np.max(rms)) if np.max(rms) > 0 else 1.0
    norm_rms = rms / max_rms
    low_curve = band_curve(low_mask)
    vocal_curve = band_curve(vocal_mask)
    high_curve = band_curve(high_mask)

    peaks = _pick_flux_peaks(norm_rms, norm_rms, hop_sec, fps, min_gap_sec, 2.15)
    low_peaks = _pick_flux_peaks(low_curve, low_curve, hop_sec, fps, min_gap_sec, 2.05)

    # 提取人声中频（300-3400Hz）连续激活区间（对 70ms 滑动平滑后阈值判定，避免短促噪音碎片）
    kernel = np.ones(7, dtype=np.float32) / 7.0
    vocal_smooth = np.convolve(vocal_curve, kernel, mode="same")
    vocal_thresh = max(0.08, float(np.percentile(vocal_smooth, 25)) * 1.45)
    vocal_segments = []
    in_vox = False
    vox_start = 0
    for i, val in enumerate(vocal_smooth):
        if val >= vocal_thresh and not in_vox:
            in_vox = True
            vox_start = i
        elif (val < vocal_thresh or i == len(vocal_smooth) - 1) and in_vox:
            in_vox = False
            dur = (i - vox_start) * hop_sec
            if dur >= 0.18:
                s_sec = vox_start * hop_sec
                e_sec = i * hop_sec
                vocal_segments.append(
                    {
                        "startSec": round(s_sec, 3),
                        "endSec": round(e_sec, 3),
                        "startFrame": int(round(s_sec * fps)),
                        "endFrame": int(round(e_sec * fps)),
                        "peakEnergy": round(float(np.max(vocal_smooth[vox_start : i + 1])), 3),
                    }
                )

    # 探测真空静默/骤降断拍窗口
    silences = []
    in_silence = False
    sil_start = 0
    seen_sound = False
    for i, val in enumerate(norm_rms):
        if val > 0.12:
            seen_sound = True
        if not seen_sound:
            continue
        if val < 0.045 and not in_silence:
            in_silence = True
            sil_start = i
        elif (val >= 0.045 or i == len(norm_rms) - 1) and in_silence:
            in_silence = False
            dur = (i - sil_start) * hop_sec
            if dur >= 0.12:
                s_sec = sil_start * hop_sec
                e_sec = i * hop_sec
                silences.append(
                    {
                        "startSec": round(s_sec, 3),
                        "endSec": round(e_sec, 3),
                        "startFrame": int(round(s_sec * fps)),
                        "endFrame": int(round(e_sec * fps)),
                        "durationSec": round(dur, 3),
                    }
                )

    # 每 2 秒汇总三频段平均能量轮廓
    sec_step = 2.0
    step_hops = max(1, int(sec_step / hop_sec))
    sections = []
    for s_idx in range(0, len(norm_rms), step_hops):
        sl = slice(s_idx, s_idx + step_hops)
        t0 = s_idx * hop_sec
        t1 = min(duration_sec, (s_idx + len(norm_rms[sl])) * hop_sec)
        avg_e = float(np.mean(norm_rms[sl]))
        level = "high" if avg_e >= 0.45 else ("mid" if avg_e >= 0.2 else "low")
        sections.append(
            {
                "startSec": round(t0, 2),
                "endSec": round(t1, 2),
                "avgEnergy": round(avg_e, 3),
                "lowEnergy": round(float(np.mean(low_curve[sl])), 3),
                "vocalEnergy": round(float(np.mean(vocal_curve[sl])), 3),
                "highEnergy": round(float(np.mean(high_curve[sl])), 3),
                "intensity": level,
            }
        )

    return {
        "durationSec": round(duration_sec, 3),
        "sampleRate": sr,
        "fps": fps,
        "totalFrames": int(round(duration_sec * fps)),
        "peakCount": len(peaks),
        "peaks": peaks,
        "lowPeakCount": len(low_peaks),
        "lowPeaks": low_peaks,
        "vocalSegments": vocal_segments,
        "silences": silences,
        "energyProfile": sections,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="分析音频低频鼓点、人声中频激活区与静默断拍区间。")
    parser.add_argument("audio", help="输入音频路径（支持 WAV，有 ffmpeg 时自动解码 MP3/M4A/FLAC）")
    parser.add_argument("--fps", type=int, default=60, choices=[24, 30, 60], help="目标工程帧率（默认 60）")
    parser.add_argument("--min-gap", type=float, default=0.14, help="瞬态峰值最小间隔秒数（默认 0.14）")
    parser.add_argument("--out", default="", help="输出 JSON 路径（可选）")
    args = parser.parse_args()

    if not os.path.isfile(args.audio):
        print(f"错误: 找不到音频文件 '{args.audio}'", file=sys.stderr)
        sys.exit(1)

    samples, sr, ffmpeg = load_audio_with_fallback(args.audio)
    result = analyze_events(samples, sr, args.fps, args.min_gap)

    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

    print(
        f"音频时长: {result['durationSec']}s | 采样率: {result['sampleRate']}Hz | "
        f"总帧数({args.fps}fps): {result['totalFrames']} | FFmpeg: {ffmpeg or '未用到/未检出'}"
    )
    print(
        f"全频峰值: {result['peakCount']} | 低频鼓点(20-160Hz): {result['lowPeakCount']} | "
        f"人声激活段(300-3400Hz): {len(result['vocalSegments'])} | 静默窗: {len(result['silences'])}"
    )
    for p in result["lowPeaks"][:8]:
        print(f"  [LOW_BEAT] {p['timeSec']:6.3f}s (F{p['frame']:05d}) str={p['strength']:.3f}")
    for v in result["vocalSegments"][:8]:
        print(f"  [VOCAL]    {v['startSec']:6.3f}s -> {v['endSec']:6.3f}s (F{v['startFrame']:05d}..F{v['endFrame']:05d})")
    for s in result["silences"]:
        print(f"  [SILENCE]  {s['startSec']:.3f}s -> {s['endSec']:.3f}s (F{s['startFrame']}..F{s['endFrame']})")
    if args.out:
        print(f"已写入: {args.out}")


if __name__ == "__main__":
    main()
