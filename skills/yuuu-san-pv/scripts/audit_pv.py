#!/usr/bin/env python3
"""
《雨伞PV》L0 确定性红/绿门禁对账脚本：
1. 校验 manifest 时间轴连续性（无负时长、无重叠、无意外空洞）；
2. 查找权威歌词中尚未在镜头清单或源码出现的文本；
3. 校验防平庸结构约束（相邻 layoutArchetype 不重复、外壳连包 <=2、energyTier 标注）；
4. 结合 audio_events.json 核查关键切镜与最近低频鼓点/人声激活边界的帧差告警。
存在 FAIL 项时以退出码 1 阻断，全通过则以退出码 0 放行。
"""

import argparse
import json
import os
import re
import sys


def strip_js_comments(text: str) -> str:
    """移除 JS 单行与块级注释（保留字符串字面量内的 // 符号）。"""
    out = []
    i = 0
    n = len(text)
    in_str = None
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
        else:
            if ch in ('"', "'", "`"):
                in_str = ch
                out.append(ch)
                i += 1
            elif text.startswith("//", i):
                nl = text.find("\n", i)
                i = n if nl == -1 else nl
            elif text.startswith("/*", i):
                end = text.find("*/", i + 2)
                i = n if end == -1 else end + 2
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def parse_manifest(path: str) -> tuple[int, list[dict]]:
    """支持解析标准 JSON 或 JS 模块（含 SCENES_MANIFEST 数组）。"""
    with open(path, "r", encoding="utf-8-sig") as f:
        raw = f.read()

    if path.lower().endswith(".json"):
        data = json.loads(raw)
        if isinstance(data, list):
            return 60, data
        return int(data.get("fps", 60)), data.get("scenes", [])

    cleaned = strip_js_comments(raw)
    fps_match = re.search(r"\bFPS\s*=\s*(\d+)", cleaned)
    fps = int(fps_match.group(1)) if fps_match else 60

    arr_match = re.search(r"SCENES_MANIFEST\s*=\s*\[", cleaned)
    start_idx = arr_match.end() - 1 if arr_match else cleaned.find("[")
    if start_idx == -1:
        raise ValueError(f"无法在 '{path}' 中找到场景数组")

    # 匹配外层方括号范围
    depth = 0
    in_str = None
    end_idx = -1
    for i in range(start_idx, len(cleaned)):
        ch = cleaned[i]
        if in_str:
            if ch == "\\" and i + 1 < len(cleaned):
                continue
            if ch == in_str:
                in_str = None
        else:
            if ch in ('"', "'", "`"):
                in_str = ch
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    end_idx = i + 1
                    break

    if end_idx == -1:
        raise ValueError(f"'{path}' 中的场景数组括号未闭合")

    arr_body = cleaned[start_idx:end_idx]
    # 从每个 {...} 对象字面量抽取常见键值
    scenes = []
    obj_depth = 0
    obj_start = -1
    in_str = None
    for i, ch in enumerate(arr_body):
        if in_str:
            if ch == "\\":
                continue
            if ch == in_str:
                in_str = None
        else:
            if ch in ('"', "'", "`"):
                in_str = ch
            elif ch == "{":
                if obj_depth == 0:
                    obj_start = i
                obj_depth += 1
            elif ch == "}":
                obj_depth -= 1
                if obj_depth == 0 and obj_start != -1:
                    block = arr_body[obj_start : i + 1]
                    scenes.append(_extract_js_object_fields(block))
                    obj_start = -1
    return fps, scenes


def _extract_js_object_fields(block: str) -> dict:
    item: dict = {}
    for key in (
        "id",
        "title",
        "lyric",
        "lyrics",
        "text",
        "polarity",
        "energyTier",
        "energy",
        "layoutArchetype",
        "layout",
        "shell",
        "wrapper",
        "batch",
        "motifAnchor",
    ):
        m = re.search(rf'\b{key}\s*:\s*(["\'])(.*?)\1', block)
        if m:
            item[key] = m.group(2)
        else:
            mn = re.search(rf"\b{key}\s*:\s*(-?\d+(?:\.\d+)?)", block)
            if mn:
                val = mn.group(1)
                item[key] = float(val) if "." in val else int(val)

    for num_key in ("act", "startSec", "endSec", "startFrame", "endFrame"):
        m = re.search(rf"\b{num_key}\s*:\s*(-?\d+(?:\.\d+)?)", block)
        if m:
            v = m.group(1)
            item[num_key] = float(v) if "." in v else int(v)
    return item


def normalize_text(s: str) -> str:
    """去除常见中英文标点与空白以便核对唱词覆盖率。"""
    return re.sub(r'[\s\.,!\?;:\'"“”‘’、。！？；：·…—\-/\(\)\[\]《》]+', "", s).lower()


def load_lyrics_lines(path: str) -> list[tuple[float | None, str]]:
    """读取普通文本或 LRC 歌词，返回 [(可选秒数, 原文行)]。"""
    lines = []
    lrc_re = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
    metadata = re.compile(r"^(?:\[[a-z][a-z0-9_-]*|ti|ar|al|by|offset):", re.I)
    with open(path, "r", encoding="utf-8-sig") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or metadata.match(line):
                continue
            timestamps = lrc_re.findall(line)
            line = lrc_re.sub("", line).strip()
            if normalize_text(line):
                if timestamps:
                    lines.extend((int(minutes) * 60 + float(seconds), line)
                                 for minutes, seconds in timestamps)
                else:
                    lines.append((None, line))
    return lines


def collect_scenes_code_corpus(scenes_dir: str) -> str:
    """汇总 scenes 目录下全部 JS 代码文本以辅助校验唱词覆盖。"""
    chunks = []
    if not scenes_dir or not os.path.isdir(scenes_dir):
        return ""
    for root, _, files in os.walk(scenes_dir):
        for fn in files:
            if fn.endswith((".js", ".ts", ".json")):
                with open(os.path.join(root, fn), "r", encoding="utf-8", errors="ignore") as f:
                    chunks.append(f.read())
    return "\n".join(chunks)


def run_audit(
    fps: int,
    scenes: list[dict],
    lyrics_path: str,
    scenes_dir: str,
    audio_events_path: str,
    batch_filter: str,
) -> tuple[int, int]:
    fails = 0
    warns = 0

    def fail(msg: str) -> None:
        nonlocal fails
        fails += 1
        print(f"[FAIL] {msg}")

    def warn(msg: str) -> None:
        nonlocal warns
        warns += 1
        print(f"[WARN] {msg}")

    def ok(msg: str) -> None:
        print(f"[PASS] {msg}")

    if not scenes:
        fail("manifest 中没有解析到任何 Scene")
        return fails, warns

    target_scenes = (
        [s for s in scenes if str(s.get("batch", "")) == str(batch_filter)]
        if batch_filter
        else scenes
    )
    if not target_scenes:
        fail(f"未找到 batch={batch_filter} 对应的 Scene")
        return fails, warns

    # 1. 时间轴连续性与单调性检查（基于全量 scenes，确保接缝不断裂）
    prev_end = None
    tl_errors = 0
    for idx, s in enumerate(scenes):
        sid = s.get("id", f"#{idx+1}")
        st = s.get("startSec")
        et = s.get("endSec")
        if st is None or et is None:
            if "startFrame" in s and "endFrame" in s:
                st = s["startFrame"] / float(fps)
                et = s["endFrame"] / float(fps)
            else:
                fail(f"{sid} 缺少 startSec/endSec 或 startFrame/endFrame")
                tl_errors += 1
                continue
        if et <= st:
            fail(f"{sid} 时长非法: start={st}, end={et}")
            tl_errors += 1
        if prev_end is not None:
            gap = st - prev_end
            if gap < -0.02:
                fail(f"{sid} 与上一镜时间重叠 {-gap:.3f}s (prevEnd={prev_end}, start={st})")
                tl_errors += 1
            elif gap > 0.05:
                fail(f"{sid} 与上一镜存在 {gap:.3f}s 空白断层 (prevEnd={prev_end}, start={st})")
                tl_errors += 1
        prev_end = et

    if tl_errors == 0:
        ok(f"时间轴连续性校验通过：共 {len(scenes)} 镜，总时长 {prev_end:.3f}s ({int(round(prev_end * fps))} 帧 @ {fps}fps)")

    # 2. 防平庸结构检查（相邻 layoutArchetype、连续外壳、energyTier）
    prev_layout = None
    same_shell_run = 0
    prev_shell = None
    missing_energy = 0
    missing_layout = 0
    layout_errors = 0

    for idx, s in enumerate(target_scenes):
        sid = s.get("id", f"#{idx+1}")
        layout = s.get("layoutArchetype") or s.get("layout")
        if not layout:
            missing_layout += 1
        else:
            if layout == prev_layout:
                fail(f"{sid} 与上一镜复用了相同的 layoutArchetype='{layout}'")
                layout_errors += 1
            prev_layout = layout

        shell = s.get("shell") or s.get("wrapper")
        if shell:
            if shell == prev_shell:
                same_shell_run += 1
                if same_shell_run > 2:
                    fail(f"{sid} 连续 {same_shell_run} 镜套用同一外壳 shell='{shell}'（上限 2 镜）")
            else:
                prev_shell = shell
                same_shell_run = 1
        else:
            prev_shell = None
            same_shell_run = 0

        if not (s.get("energyTier") or s.get("energy")):
            missing_energy += 1

    if missing_layout > 0:
        warn(f"{missing_layout} 个 Scene 未显式标注 layoutArchetype（建议在分镜/manifest 中补全以便自动防撞车）")
    elif layout_errors == 0:
        ok("相邻镜头 layoutArchetype 差异校验通过")

    if missing_energy > 0:
        warn(f"{missing_energy} 个 Scene 未标注 energyTier (E1/E2/E3)")

    # 3. 权威唱词覆盖率检查
    if lyrics_path:
        if not os.path.isfile(lyrics_path):
            fail(f"找不到歌词文件 '{lyrics_path}'")
        else:
            lyric_lines = load_lyrics_lines(lyrics_path)
            if not lyric_lines:
                fail("歌词文件没有可核对的歌词行")
            corpus_parts = []
            for s in scenes:
                for k in ("title", "lyric", "lyrics", "text"):
                    if k in s and isinstance(s[k], str):
                        corpus_parts.append(s[k])
            if scenes_dir:
                corpus_parts.append(collect_scenes_code_corpus(scenes_dir))
            norm_corpus = normalize_text("\n".join(corpus_parts))

            missing_lines = []
            for ts, line in lyric_lines:
                nl = normalize_text(line)
                if nl and nl not in norm_corpus:
                    missing_lines.append((ts, line))
            if missing_lines:
                for ts, line in missing_lines:
                    ts_lbl = f"@{ts:.2f}s " if ts is not None else ""
                    fail(f"唱词遗漏: {ts_lbl}'{line}' 未出现在 manifest 或 scenes 代码中")
            elif lyric_lines:
                ok(f"唱词文本命中：{len(lyric_lines)} 行均可找到，出现次数和时间仍需核对")

    # 4. 声学瞬态/人声边界帧差参考检查
    if audio_events_path:
        if not os.path.isfile(audio_events_path):
            warn(f"找不到音频特征文件 '{audio_events_path}'，跳过卡点核对")
        else:
            with open(audio_events_path, "r", encoding="utf-8") as f:
                ev = json.load(f)
            anchor_frames = [p["frame"] for p in ev.get("lowPeaks", [])] + [
                p["frame"] for p in ev.get("peaks", [])
            ] + [v["startFrame"] for v in ev.get("vocalSegments", [])]
            anchor_frames = sorted(set(anchor_frames))
            if anchor_frames:
                far_cuts = []
                for s in target_scenes:
                    sf = s.get("startFrame")
                    if sf is None and "startSec" in s:
                        sf = int(round(s["startSec"] * fps))
                    if sf is None or sf == 0:
                        continue
                    nearest = min(anchor_frames, key=lambda af: abs(af - sf))
                    diff = abs(nearest - sf)
                    if diff > 10:
                        far_cuts.append((s.get("id", "?"), sf, nearest, diff))
                if far_cuts:
                    for sid, sf, nearest, diff in far_cuts[:8]:
                        warn(f"{sid} 入镜帧 F{sf} 距离最近音频事件 F{nearest} 相差 {diff} 帧（>10F，请人工核实是否有意留白）")
                else:
                    ok("全部目标镜头入镜帧均落在音频事件 ±10 帧窗口内")

    return fails, warns


def main() -> None:
    parser = argparse.ArgumentParser(description="《雨伞PV》L0 确定性红/绿门禁对账脚本")
    parser.add_argument("--manifest", required=True, help="manifest.js 或 manifest.json 路径")
    parser.add_argument("--lyrics", default="", help="权威歌词文件（纯文本或 LRC，可选）")
    parser.add_argument("--scenes-dir", default="", help="场景源码目录（辅助唱词核对，可选）")
    parser.add_argument("--audio-events", default="", help="analyze_audio.py 输出的 JSON 路径（可选）")
    parser.add_argument("--batch", default="", help="仅检查指定 batch 编号（可选）")
    args = parser.parse_args()

    if not os.path.isfile(args.manifest):
        print(f"[FAIL] 找不到 manifest 文件: {args.manifest}", file=sys.stderr)
        sys.exit(1)

    fps, scenes = parse_manifest(args.manifest)
    fails, warns = run_audit(
        fps,
        scenes,
        args.lyrics,
        args.scenes_dir,
        args.audio_events,
        args.batch,
    )
    print(f"--- AUDIT SUMMARY: {fails} FAIL, {warns} WARN ---")
    sys.exit(1 if fails > 0 else 0)


if __name__ == "__main__":
    main()
