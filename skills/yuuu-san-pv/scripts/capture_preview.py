#!/usr/bin/env python3
"""
《雨伞PV》零 Playwright 依赖真机无头渲染脚本：
使用 Python 标准库本地 HTTP 服务 + 本机 Chrome/Edge (CDP WebSocket) 驱动 window.__PV_DEBUG__.seekFrame(f)：
1. 生成高解析批级审片联络表（--sheet，单格 >=800px 宽，拒绝邮票糊图）；
2. 生成关键转场连帧横条（--filmstrip，固定抓取 [-2, 0, +2, +10] 帧）；
3. 导出带对应段原曲音频的 720p/30fps 预览 MP4 或 1080p/60fps 终版成片（--mp4）。
"""

import argparse
import base64
import http.server
import json
import math
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from PIL import Image, ImageDraw

# 复用同目录的 audit_pv.parse_manifest 与 analyze_audio.find_ffmpeg
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from analyze_audio import find_ffmpeg  # noqa: E402
from audit_pv import parse_manifest  # noqa: E402


def find_browser_exe() -> str | None:
    """探测本机 Chrome 或 Edge 可执行文件。"""
    candidates = [
        os.environ.get("PV_BROWSER_EXE", ""),
        shutil.which("chrome") or "",
        shutil.which("msedge") or "",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates.append(os.path.join(local_app, "Google", "Chrome", "Application", "chrome.exe"))
        candidates.append(os.path.join(local_app, "Microsoft", "Edge", "Application", "msedge.exe"))
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return None


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class QuietStaticHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_static_server(project_dir: str) -> tuple[http.server.ThreadingHTTPServer, int]:
    def handler(*args, **kwargs):
        return QuietStaticHandler(*args, directory=project_dir, **kwargs)

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


class MinimalCDP:
    """纯标准库 RFC6455 WebSocket + CDP 协议客户端。"""

    def __init__(self, ws_url: str):
        assert ws_url.startswith("ws://"), f"不支持的 WS 地址: {ws_url}"
        rest = ws_url[5:]
        host_port, path = rest.split("/", 1)
        host, port = host_port.split(":")
        self.sock = socket.create_connection((host, int(port)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket 握手失败")
            buf += chunk
        self._id = 0

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("WebSocket 连接提前断开")
            buf.extend(chunk)
        return bytes(buf)

    def _send_text(self, text: str) -> None:
        data = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(data)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack(">H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack(">Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def _recv_frame(self) -> tuple[int, bytes]:
        b1, b2 = self._recv_exact(2)
        opcode = b1 & 0x0F
        masked = (b2 & 0x80) != 0
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack(">H", self._recv_exact(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if masked else b""
        payload = self._recv_exact(length)
        if masked:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return opcode, payload

    def _recv_message(self) -> str:
        fragments = bytearray()
        while True:
            opcode, payload = self._recv_frame()
            if opcode == 0x8:  # close
                raise ConnectionError("WebSocket 远端关闭")
            if opcode == 0x9:  # ping -> pong
                continue
            if opcode in (0x1, 0x2, 0x0):
                fragments.extend(payload)
                # 简化：假定 CDP 消息按单/末帧完整返回；若首字节 '{' 已成完整 JSON 即返回
                if opcode != 0x0 or payload:
                    try:
                        txt = fragments.decode("utf-8")
                        json.loads(txt)
                        return txt
                    except Exception:
                        continue

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        cid = self._id
        msg = json.dumps({"id": cid, "method": method, "params": params or {}})
        self._send_text(msg)
        while True:
            raw = self._recv_message()
            obj = json.loads(raw)
            if obj.get("id") == cid:
                if "error" in obj:
                    raise RuntimeError(f"CDP 错误 {method}: {obj['error']}")
                return obj.get("result", {})

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def open_headless_page(browser_exe: str, url: str, width: int, height: int):
    """启动独立临时无头 Chrome/Edge，打开目标页面并连接 CDP。"""
    cdp_port = find_free_port()
    user_data = tempfile.mkdtemp(prefix="pv_cdp_")
    cmd = [
        browser_exe,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--autoplay-policy=no-user-gesture-required",
        f"--remote-debugging-port={cdp_port}",
        f"--user-data-dir={user_data}",
        f"--window-size={width},{height}",
        url,
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    ws_url = None
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=2) as resp:
                targets = json.loads(resp.read().decode("utf-8"))
                for t in targets:
                    if t.get("type") == "page" and "webSocketDebuggerUrl" in t:
                        ws_url = t["webSocketDebuggerUrl"]
                        break
            if ws_url:
                break
        except Exception:
            time.sleep(0.2)

    if not ws_url:
        proc.kill()
        shutil.rmtree(user_data, ignore_errors=True)
        raise RuntimeError("无头浏览器启动超时，未能获取 CDP WebSocket 地址")

    cdp = MinimalCDP(ws_url)
    cdp.call(
        "Emulation.setDeviceMetricsOverride",
        {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
    )

    # 等待页面与 __PV_DEBUG__ 挂载完成
    ready_deadline = time.time() + 15.0
    while time.time() < ready_deadline:
        res = cdp.call(
            "Runtime.evaluate",
            {
                "expression": "Boolean(document.readyState === 'complete' && window.__PV_DEBUG__ && typeof window.__PV_DEBUG__.seekFrame === 'function')",
                "returnByValue": True,
            },
        )
        if res.get("result", {}).get("value") is True:
            return proc, user_data, cdp
        time.sleep(0.15)

    cdp.close()
    proc.kill()
    shutil.rmtree(user_data, ignore_errors=True)
    raise RuntimeError("页面加载超时，或未挂载 window.__PV_DEBUG__.seekFrame(f)")


def capture_frame_png(cdp: MinimalCDP, frame: float, out_path: str) -> None:
    """跳转指定帧号、等待双 rAF 提交合成器后截全屏 PNG。"""
    expr = (
        f"(async () => {{"
        f"  window.__PV_DEBUG__.seekFrame({frame});"
        f"  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));"
        f"  return true;"
        f"}})()"
    )
    cdp.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
    shot = cdp.call("Page.captureScreenshot", {"format": "png"})
    raw = base64.b64decode(shot["data"])
    with open(out_path, "wb") as f:
        f.write(raw)


def build_grid_sheet(items: list[tuple[str, str]], out_path: str, cell_w: int = 800, cols: int = 3) -> None:
    """拼接单格 >=800px 宽的高清审片联络表。"""
    if not items:
        return
    cell_h = int(round(cell_w * 9 / 16))
    header_h = 34
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + header_h)), (14, 17, 23))
    draw = ImageDraw.Draw(sheet)

    for idx, (label, img_path) in enumerate(items):
        r = idx // cols
        c = idx % cols
        x0 = c * cell_w
        y0 = r * (cell_h + header_h)
        with Image.open(img_path) as im:
            resized = im.convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            sheet.paste(resized, (x0, y0 + header_h))
        draw.rectangle([x0, y0, x0 + cell_w - 1, y0 + header_h - 1], fill=(8, 10, 14))
        draw.rectangle([x0, y0, x0 + cell_w - 1, y0 + cell_h + header_h - 1], outline=(48, 56, 70), width=1)
        draw.text((x0 + 12, y0 + 10), label, fill=(235, 242, 248))

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    sheet.save(out_path)


def scene_frame(scene: dict, edge: str, fps: int) -> int:
    frame = scene.get(f"{edge}Frame")
    if frame is not None:
        return int(round(frame))
    return int(round(scene[f"{edge}Sec"] * fps))


def main() -> None:
    parser = argparse.ArgumentParser(description="《雨伞PV》批级高清联络表、转场连帧条与带声预览 MP4 工具")
    parser.add_argument("--project", required=True, help="PV 网页工程根目录")
    parser.add_argument("--entry", default="index.html?capture=1", help="入口相对 URL（默认 index.html?capture=1）")
    parser.add_argument("--manifest", default="", help="manifest.js / .json 路径")
    parser.add_argument("--scenes", default="", help="逗号分隔场景 ID，如 S05,S06,S07")
    parser.add_argument("--frames", default="", help="手工指定帧列表，如 0:S01_IN,90:S01_MID")
    parser.add_argument("--sheet", default="", help="输出高清联络表路径（单格>=800px）")
    parser.add_argument("--filmstrip", default="", help="输出转场 [-2,0,+2,+10] 连帧条路径")
    parser.add_argument("--mp4", default="", help="输出带原声 MP4 视频路径")
    parser.add_argument("--audio", default="", help="原曲音频路径（混流进 MP4）")
    parser.add_argument("--start", type=float, default=0.0, help="MP4 起始秒数")
    parser.add_argument("--end", type=float, default=0.0, help="MP4 结束秒数")
    parser.add_argument("--full", action="store_true", help="导出 manifest 全片")
    parser.add_argument("--fps", type=int, default=30, choices=[15, 24, 30, 60], help="视频帧率（预览默认 30）")
    parser.add_argument("--width", type=int, default=1280, help="渲染宽度（默认 1280）")
    parser.add_argument("--height", type=int, default=720, help="渲染高度（默认 720）")
    args = parser.parse_args()

    if not args.sheet and not args.filmstrip and not args.mp4:
        parser.error("请至少指定 --sheet、--filmstrip 或 --mp4 之一")
    if not os.path.isdir(args.project):
        parser.error(f"工程目录不存在: {args.project}")
    if args.manifest and not os.path.isfile(args.manifest):
        parser.error(f"manifest 文件不存在: {args.manifest}")
    if args.audio and not os.path.isfile(args.audio):
        parser.error(f"音频文件不存在: {args.audio}")

    manifest_fps, scenes = parse_manifest(args.manifest) if args.manifest else (60, [])
    if manifest_fps <= 0:
        parser.error("manifest 的帧率须大于 0")
    selected_scenes = scenes
    if args.scenes:
        want = {value.strip() for value in args.scenes.split(",") if value.strip()}
        available = {scene.get("id") for scene in scenes}
        if not want or want - available:
            parser.error(f"--scenes 需要 manifest 中存在的镜头 ID: {args.scenes}")
        selected_scenes = [scene for scene in scenes if scene.get("id") in want]
    if (args.sheet or args.filmstrip) and not (selected_scenes or args.frames):
        parser.error("生成联络表或转场连帧条需要 manifest 镜头或 --frames")

    if args.mp4:
        start_sec, end_sec = args.start, args.end
        if args.full:
            if not scenes:
                parser.error("--full 需要用 --manifest 指定含镜头的时间轴")
            start_sec = 0.0
            end_sec = scene_frame(scenes[-1], "end", manifest_fps) / manifest_fps
        if not (math.isfinite(start_sec) and math.isfinite(end_sec) and 0 <= start_sec < end_sec):
            parser.error("MP4 需要有效区间（--start/--end，或 --full 配 --manifest）")

    browser_exe = find_browser_exe()
    if not browser_exe:
        print("错误: 未检测到本机 Chrome 或 Edge，无法执行无头截图。", file=sys.stderr)
        sys.exit(2)

    httpd, http_port = start_static_server(os.path.abspath(args.project))
    url = f"http://127.0.0.1:{http_port}/{args.entry.lstrip('/')}"
    tmp_dir = tempfile.mkdtemp(prefix="pv_cap_")
    proc = None
    user_data = None
    cdp = None

    try:
        proc, user_data, cdp = open_headless_page(browser_exe, url, args.width, args.height)

        # 1) 高清联络表 (--sheet)
        if args.sheet:
            targets: list[tuple[str, float]] = []
            if args.frames:
                for tok in args.frames.split(","):
                    tok = tok.strip()
                    if not tok:
                        continue
                    if ":" in tok:
                        f_str, lbl = tok.split(":", 1)
                        targets.append((lbl, float(f_str)))
                    else:
                        targets.append((f"F{tok}", float(tok)))
            elif selected_scenes:
                for s in selected_scenes:
                    sid = s.get("id", "S")
                    sf = scene_frame(s, "start", manifest_fps)
                    ef = scene_frame(s, "end", manifest_fps)
                    mid = int(round((sf + ef) * 0.5))
                    targets.append((f"{sid} IN (F{sf+6})", float(min(ef - 1, sf + 6))))
                    targets.append((f"{sid} MID (F{mid})", float(mid)))

            if not targets:
                parser.error("联络表需要至少一个有效帧")
            sheet_items = []
            for idx, (lbl, f) in enumerate(targets[:9]):
                png_p = os.path.join(tmp_dir, f"sheet_{idx:02d}.png")
                capture_frame_png(cdp, f, png_p)
                sheet_items.append((lbl, png_p))
            cols = 2 if len(sheet_items) <= 4 else 3
            build_grid_sheet(sheet_items, args.sheet, cell_w=800, cols=cols)
            print(f"高清联络表已生成 ({len(sheet_items)} 格, 单格 800px 宽): {args.sheet}")

        # 2) 转场 [-2, 0, +2, +10] 连帧条 (--filmstrip)
        if args.filmstrip:
            cut_points = []
            if selected_scenes:
                for s in selected_scenes:
                    sf = scene_frame(s, "start", manifest_fps)
                    if sf > 2:
                        cut_points.append((s.get("id", "CUT"), sf))
            if not cut_points and args.frames:
                first_f = float(args.frames.split(",")[0].split(":")[0])
                cut_points.append(("CUT", int(round(first_f))))

            if not cut_points:
                parser.error("转场连帧条需要镜头切点或 --frames 指定的帧")
            strip_items = []
            for sid, sf in cut_points[:3]:
                for delta in (-2, 0, 2, 10):
                    f = max(0, sf + delta)
                    png_p = os.path.join(tmp_dir, f"strip_{sid}_{delta:+d}.png")
                    capture_frame_png(cdp, float(f), png_p)
                    strip_items.append((f"{sid} {delta:+d}F (F{f})", png_p))
            build_grid_sheet(strip_items, args.filmstrip, cell_w=480, cols=4)
            print(f"转场连帧条已生成: {args.filmstrip}")

        # 3) 带原声 MP4 (--mp4)
        if args.mp4:
            ffmpeg = find_ffmpeg()
            if not ffmpeg:
                print("错误: 未检测到 ffmpeg，无法混流导出 MP4。", file=sys.stderr)
                sys.exit(2)

            dur = end_sec - start_sec
            total_out_frames = max(1, int(round(dur * args.fps)))
            video_duration = total_out_frames / args.fps
            seq_dir = os.path.join(tmp_dir, "mp4_seq")
            os.makedirs(seq_dir, exist_ok=True)

            # 注意：window.__PV_DEBUG__.seekFrame 接收的是项目主时钟帧号（通常按 manifest_fps=60 定义）
            for k in range(total_out_frames):
                t_sec = start_sec + (k / float(args.fps))
                proj_frame = t_sec * manifest_fps
                capture_frame_png(cdp, proj_frame, os.path.join(seq_dir, f"frame_{k:05d}.png"))

            os.makedirs(os.path.dirname(os.path.abspath(args.mp4)), exist_ok=True)
            cmd = [
                ffmpeg,
                "-y",
                "-v",
                "error",
                "-framerate",
                str(args.fps),
                "-i",
                os.path.join(seq_dir, "frame_%05d.png"),
            ]
            if args.audio:
                cmd.extend(["-ss", f"{start_sec:.6f}", "-t", f"{video_duration:.6f}", "-i", args.audio])
            cmd.extend(["-map", "0:v:0"])
            cmd.extend(
                [
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "16",
                    "-movflags",
                    "+faststart",
                ]
            )
            if args.audio:
                # 视频长度由画面帧数决定，音频不足时保留全片画面。
                cmd.extend(["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"])
            cmd.append(args.mp4)
            subprocess.run(cmd, check=True)
            print(f"预览/成片 MP4 已生成 ({args.width}x{args.height} @ {args.fps}fps, {video_duration:.2f}s): {args.mp4}")

    finally:
        if cdp:
            cdp.close()
        if proc:
            try:
                proc.terminate()
                proc.wait(timeout=4)
            except Exception:
                proc.kill()
        if user_data:
            shutil.rmtree(user_data, ignore_errors=True)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        httpd.shutdown()


if __name__ == "__main__":
    main()
