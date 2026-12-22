"""仅从本地媒体的指定音轨建立自包含的歌词工程。"""
import argparse
import csv
import hashlib
from fractions import Fraction
import json
import math
from pathlib import Path
import shutil
import subprocess as sp
import sys
import wave

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def audio_info(source, track):
    raw = sp.check_output(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                           "-select_streams", "a", "-show_entries",
                           "stream=sample_rate,channels,codec_name,profile,time_base,duration_ts,start_pts,nb_frames:format=format_name",
                           "-of", "json", str(source)])
    result = json.loads(raw)
    tracks = result["streams"]
    if track is None and len(tracks)>1:
        raise ValueError(f"共 {len(tracks)} 条音轨。先核对所需版本，再用 --track 指定从 0 起的编号")
    idx = 0 if track is None else track
    if not 0 <= idx < len(tracks):
        raise ValueError("没有所选音轨，请核对输入和从 0 起算的音轨编号")
    meta = tracks[idx]
    # MOV/MP4 把 AAC 末包的有效采样写入音轨时间表。解码器仍会补满整帧。
    limit = None
    if ("mov" in result["format"]["format_name"].split(",") and meta["codec_name"]=="aac"
            and meta.get("duration_ts") and Fraction(meta["time_base"])*int(meta["sample_rate"])==1):
        limit = int(meta["duration_ts"])
    return idx, meta, limit


def aac_packets(path, track):
    data = sp.check_output(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                            "-select_streams", f"a:{track}", "-show_entries",
                            "packet=pts,duration,data_hash", "-show_data_hash", "sha256",
                            "-of", "json", str(path)])
    return json.loads(data).get("packets", [])


def complete_aac(path, track, meta, decoded):
    # 部分录音的包时间有微小抖动。只接受零起点、整帧、无缺包且全程偏差不足一帧画面的 LC。
    if (meta.get("profile") != "LC" or meta.get("start_pts") != 0
            or str(meta.get("nb_frames")) != str(decoded // 1024) or decoded % 1024):
        return None
    packets = aac_packets(path, track)
    rate = int(meta["sample_rate"])
    if not packets or len(packets)*1024 != decoded or packets[-1].get("duration") != 1024:
        return None
    pts = 0
    for i, packet in enumerate(packets):
        if (packet.get("pts") != pts or packet.get("duration", 0) <= 0
                or abs(pts - i*1024)*60 >= rate or not packet.get("data_hash")):
            return None
        pts += packet["duration"]
    if abs(pts - int(meta["duration_ts"])) > 1 or not 0 < (pts-decoded)*60 < rate:
        return None
    return packets


def digest(path):
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def analyze(folder):
    # 只作监听定位用，响度变化既不是 BPM 也不是自动歌词。
    data = sp.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(folder/"take.wav"),
                            "-ac", "1", "-ar", "12000", "-f", "f32le", "-"])
    a = np.frombuffer(data, dtype="<f4")
    if not len(a):
        raise ValueError("空选段")
    frames = np.pad(a, (0, (-len(a)) % 240)).reshape(-1, 240)
    level = np.sqrt((frames**2).mean(axis=1))
    bands = np.abs(np.fft.rfft(frames*np.hanning(240), axis=1))
    attack = np.maximum(np.diff(bands, axis=0, prepend=bands[:1]), 0).mean(axis=1)
    with (folder/"energy.csv").open("x", encoding="utf-8", newline="") as fh:
        out = csv.writer(fh)
        out.writerow(["local_s", "rms_dbfs", "spectral_rise"])
        for i, val in enumerate(level):
            out.writerow([f"{i*.02:.2f}", f"{20*math.log10(max(1e-8,val)):.2f}", f"{attack[i]:.6f}"])


def new(source, directory, start=0., end=None, track=None):
    if not source.is_file() or (track is not None and track < 0):
        raise ValueError("请指定本地媒体文件与有效音轨")
    if not math.isfinite(start) or start < 0 or (end is not None and
            (not math.isfinite(end) or end <= start)):
        raise ValueError("区间需满足 0 ≤ 起点 < 终点")
    if directory.exists():
        raise FileExistsError("工程目录已存在，请另取新名称")
    for tool in ["ffprobe", "ffmpeg"]:
        if not shutil.which(tool):
            raise RuntimeError("未找到 " + tool)
    import ink  # 在创建文件之前检查绘制环境
    import PIL
    source = source.resolve()
    track, meta, limit = audio_info(source, track)
    rate, channels = int(meta["sample_rate"]), int(meta["channels"])
    begin, stop = round(start*rate), None if end is None else round(end*rate)
    if stop is not None and stop <= begin:
        raise ValueError("区间不足一个采样")
    if limit is not None and (begin>=limit or (stop is not None and stop>limit)):
        raise ValueError(f"区间超出音轨有效末尾 {limit/rate:.9f}s")
    last = limit if stop is None else stop
    directory.mkdir(parents=True, exist_ok=False)
    args = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-n", "-protocol_whitelist", "file", "-vn", "-i", str(source),
            "-map", f"0:a:{track}", "-vn", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1"]
    filt = f"atrim=start_sample={begin}" + (f":end_sample={last}" if last is not None else "")
    wav = directory/"take.wav"
    sp.run(args + ["-af", filt+",asettb=1/sr,asetpts=N", "-c:a", "pcm_s24le", str(wav)], check=True)
    with wave.open(str(wav)) as wf:
        size = wf.getnframes()
        if wf.getframerate() != rate or wf.getnchannels() != channels:
            raise ValueError("提取前后采样率或声道数不一致")
    verified = None
    if size and stop is None and limit is not None and begin+size < limit:
        verified = complete_aac(source, track, meta, begin+size)
    if not size or (last is not None and size != last-begin and verified is None):
        raise ValueError(f"区间超过实际音频，实取 {size/rate:.6f} 秒，保留现场，请换新目录并修正区间")
    master = "take.wav"
    # 完整 AAC 只有在无损封装后仍能逐采样对上监听母带时才直拷。
    if not begin and stop is None and meta["codec_name"] == "aac":
        direct = directory/"direct.m4a"
        if sp.run(args + ["-c:a", "copy", "-movie_timescale", str(math.lcm(rate,60)), str(direct)]).returncode == 0:
            def pcm_hash(file):
                return sp.check_output(["ffmpeg", "-v", "error", "-nostdin", "-i", str(file),
                                        "-map", "0:a:0", "-af", f"atrim=end_sample={size}", "-c:a", "pcm_s24le", "-f", "hash", "-"])
            ticks = audio_info(direct, 0)[2]
            if verified is None:
                same_clock = ticks == size
            else:
                same_clock = (ticks == verified[-1]["pts"] + verified[-1]["duration"]
                              and aac_packets(direct, 0) == verified)
            if same_clock and pcm_hash(direct) == pcm_hash(wav):
                master = direct.name
        if master != direct.name:
            print("整轨 AAC 直封不一致，使用已核对的 PCM 段转 AAC", file=sys.stderr)
    analyze(directory)
    for script in ("ink.py", "scene.py", "run.py", "review.py"):
        shutil.copyfile(HERE/script, directory/script)
    shutil.copytree(HERE/"runtime", directory/"runtime", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(HERE.parent/"assets"/"fonts", directory/"fonts")
    info = dict(source=source.name, track=track, rate=rate, channels=channels,
                start=begin/rate, end=(begin+size)/rate, duration=size/rate, samples=size,
                master=master, wav_sha256=digest(wav), master_sha256=digest(directory/master),
                environment=dict(python=sys.version.split()[0], skia=ink.s.__version__,
                                 numpy=np.__version__, pillow=PIL.__version__,
                                 ffmpeg=sp.check_output(["ffmpeg", "-version"]).decode("utf8","replace").splitlines()[0]))
    if verified is not None:
        info["source_ticks"] = limit
        if master == "direct.m4a":
            info["aac_ticks"] = ticks
        print(f"AAC 包时间与采样时钟有差异，源音轨 {limit} 刻度，完整解码 {begin+size} 采样")
    for key, obj in (("project", info), ("score", {"face":[660,112,1260,630],"cues":[]})):
        (directory/(key+".json")).write_text(json.dumps(obj, ensure_ascii=False, indent=2)+"\n", "utf-8")
    print(f"音轨 {track}，源区间 [{info['start']:.6f}, {info['end']:.6f})，片长 {size/rate:.6f} 秒")
    print("试听 take.wav，再编排 score.json 和 scene.py。工程内时间从 0 开始。")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("directory", type=Path)
    ap.add_argument("--start", type=float, default=0.)
    ap.add_argument("--end", type=float)
    ap.add_argument("--track", type=int)
    new(**vars(ap.parse_args()))
