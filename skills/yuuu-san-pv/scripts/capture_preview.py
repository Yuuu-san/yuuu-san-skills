#!/usr/bin/env python3
"""
《雨伞pv》零 Playwright 依赖真机无头渲染脚本（依赖：Pillow + 本机 Chrome/Edge + 自动探测 FFmpeg，无 numpy 依赖）：
1. 生成高解析批级审片联络表（--sheet，单格 >=800px 宽，超 9 格自动分页不静默丢镜）；
2. 导出 1:1 全尺寸单帧原图（--stills-dir）；
3. 生成全部切点的转场连帧横条（--filmstrip，固定抓取 [-2, 0, +2, +10] 帧并做上下界钳位）；
4. 导出带原声 MP4（--mp4，优先调用 seekTime 防跨帧率抖动，音频短于视频时自动 apad 补静音防腰斩）。
"""

import argparse
import base64
import http.server
import json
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

sys.dont_write_bytecode = True
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from _common import find_ffmpeg, find_ffprobe, load_cjk_font  # noqa: E402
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


def preflight_audio_for_mp4(ffmpeg: str, audio_path: str) -> None:
    """在启动浏览器和渲染帧前预先核验音轨可解码性，损坏或无音频流时立即 fail-fast。"""
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-t", "0.1", "-i", audio_path, "-map", "0:a:0", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        print(f"错误: 音频文件无效、损坏或不包含可解码音轨 '{audio_path}': {detail}", file=sys.stderr)
        sys.exit(2)


def probe_media_duration(media_path: str) -> float | None:
    """尝试用 ffprobe 读取音频/视频真实时长秒数。"""
    ffprobe = find_ffprobe()
    if not ffprobe or not os.path.isfile(media_path):
        return None
    try:
        out = subprocess.check_output(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                media_path,
            ],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return float(out) if out else None
    except Exception:
        return None


def probe_video_stream_count(mp4_path: str) -> int | None:
    ffprobe = find_ffprobe()
    if not ffprobe or not os.path.isfile(mp4_path):
        return None
    try:
        out = subprocess.check_output(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                mp4_path,
            ],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return len([ln for ln in out.splitlines() if ln.strip()])
    except Exception:
        return None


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
    """符合 RFC6455 的轻量 WebSocket + CDP 客户端（支持粘包余字节、FIN 分片与 Ping->Pong）。"""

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

        buf = bytearray()
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket 握手连接中断")
            buf.extend(chunk)

        sep = bytes(buf).find(b"\r\n\r\n")
        head = bytes(buf[:sep]).decode("latin1", errors="ignore")
        status_line = head.splitlines()[0] if head else ""
        if " 101 " not in status_line:
            self.sock.close()
            raise ConnectionError(f"WebSocket 握手失败，非 101 响应: {status_line}")

        # 保留握手结束符之后的粘包余字节，防止首帧丢失或流错位
        self._buf = bytearray(buf[sep + 4 :])
        self._id = 0

    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise ConnectionError("WebSocket 连接提前断开")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _send_frame(self, opcode: int, data: bytes) -> None:
        mask = os.urandom(4)
        header = bytearray([0x80 | (opcode & 0x0F)])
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

    def _recv_frame(self) -> tuple[bool, int, bytes]:
        b1, b2 = self._recv_exact(2)
        fin = (b1 & 0x80) != 0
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
        return fin, opcode, payload

    def _recv_message(self) -> str:
        fragments = bytearray()
        while True:
            fin, opcode, payload = self._recv_frame()
            if opcode == 0x8:
                raise ConnectionError("WebSocket 远端关闭")
            if opcode == 0x9:  # Ping -> 按 RFC6455 立即回复带掩码 Pong
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:  # Pong
                continue
            if opcode in (0x1, 0x2, 0x0):
                fragments.extend(payload)
                if fin:
                    msg = fragments.decode("utf-8", errors="replace")
                    fragments.clear()
                    return msg

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        cid = self._id
        msg = json.dumps({"id": cid, "method": method, "params": params or {}})
        self._send_frame(0x1, msg.encode("utf-8"))
        while True:
            raw = self._recv_message()
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if obj.get("id") == cid:
                if "error" in obj:
                    raise RuntimeError(f"CDP 错误 {method}: {obj['error']}")
                return obj.get("result", {})

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def _kill_browser_tree(proc: subprocess.Popen, user_data: str | None) -> None:
    """可靠关闭无头浏览器及其子进程树并清理临时用户目录。"""
    if proc is not None:
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=3)
        except Exception:
            pass
        if proc.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                try:
                    proc.kill()
                except Exception:
                    pass
            try:
                proc.wait(timeout=3)
            except Exception:
                pass
    if user_data and os.path.isdir(user_data):
        for _ in range(5):
            try:
                shutil.rmtree(user_data)
                break
            except Exception:
                time.sleep(0.2)
        if os.path.isdir(user_data):
            shutil.rmtree(user_data, ignore_errors=True)


def open_headless_page(browser_exe: str, url: str, width: int, height: int):
    """启动独立无头 Chrome/Edge，强制绕过系统代理读取本地 CDP 端点并等待 __PV_DEBUG__。"""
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
    direct_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    ws_url = None
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with direct_opener.open(f"http://127.0.0.1:{cdp_port}/json/list", timeout=2) as resp:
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
        _kill_browser_tree(proc, user_data)
        raise RuntimeError("无头浏览器启动超时，未能获取本地 CDP WebSocket 地址")

    cdp = None
    try:
        cdp = MinimalCDP(ws_url)
        cdp.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
        )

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

        raise RuntimeError("页面加载超时，或未挂载 window.__PV_DEBUG__.seekFrame(f)")
    except Exception:
        if cdp:
            cdp.close()
        _kill_browser_tree(proc, user_data)
        raise


def capture_frame_png(cdp: MinimalCDP, frame_or_time: float, out_path: str, use_time: bool = False) -> None:
    """跳转指定帧/秒、检查 JS 异常、等待双 rAF 提交合成器后截全屏 PNG。"""
    call_js = (
        f"window.__PV_DEBUG__.seekTime({frame_or_time});"
        if use_time
        else f"window.__PV_DEBUG__.seekFrame({frame_or_time});"
    )
    expr = (
        f"(async () => {{"
        f"  {call_js}"
        f"  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));"
        f"  return true;"
        f"}})()"
    )
    res = cdp.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
    if "exceptionDetails" in res:
        det = res["exceptionDetails"]
        msg = det.get("exception", {}).get("description") or det.get("text") or json.dumps(det, ensure_ascii=False)
        raise RuntimeError(f"页面渲染脚本在 {'t=' if use_time else 'F='}{frame_or_time} 抛出异常: {msg}")

    shot = cdp.call("Page.captureScreenshot", {"format": "png"})
    raw = base64.b64decode(shot["data"])
    with open(out_path, "wb") as f:
        f.write(raw)


def build_grid_sheet(items: list[tuple[str, str]], out_path: str, cell_w: int = 800, cols: int = 3) -> None:
    """拼接高解析审片联络表（带 CJK 字体标题）。"""
    if not items:
        raise ValueError("拼接联络表失败：画面列表为空")
    if not os.path.splitext(out_path)[1]:
        out_path += ".png"
    cell_h = int(round(cell_w * 9 / 16))
    header_h = 36
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + header_h)), (14, 17, 23))
    draw = ImageDraw.Draw(sheet)
    font = load_cjk_font(16)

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
        draw.text((x0 + 12, y0 + 8), label, fill=(235, 242, 248), font=font)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    sheet.save(out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="《雨伞pv》批级高清联络表、全尺寸单帧、连帧条与带声预览 MP4 工具")
    parser.add_argument("--project", required=True, help="PV 网页工程根目录")
    parser.add_argument("--entry", default="index.html?capture=1", help="入口相对 URL（默认 index.html?capture=1）")
    parser.add_argument("--manifest", default="", help="manifest.js / .json 路径")
    parser.add_argument("--scenes", default="", help="逗号分隔场景 ID，如 S05,S06,S07")
    parser.add_argument("--frames", default="", help="手工指定帧列表，如 0:S01_IN,90:S01_MID")
    parser.add_argument("--sheet", default="", help="输出高清联络表路径（单格 800px 宽，超 9 格自动分页）")
    parser.add_argument("--stills-dir", default="", help="保存 1:1 全尺寸单帧 PNG 的输出目录")
    parser.add_argument("--filmstrip", default="", help="输出全部目标切点 [-2,0,+2,+10] 连帧条路径")
    parser.add_argument("--mp4", default="", help="输出带原声 MP4 视频路径")
    parser.add_argument("--audio", default="", help="原曲音频路径（混流进 MP4）")
    parser.add_argument("--start", type=float, default=0.0, help="MP4 起始秒数")
    parser.add_argument("--end", type=float, default=0.0, help="MP4 结束秒数")
    parser.add_argument("--full", action="store_true", help="导出全片")
    parser.add_argument("--fps", type=int, default=30, choices=[15, 24, 30, 60], help="视频帧率（预览默认 30）")
    parser.add_argument("--width", type=int, default=1280, help="渲染宽度（默认 1280）")
    parser.add_argument("--height", type=int, default=720, help="渲染高度（默认 720）")
    args = parser.parse_args()

    if not args.sheet and not args.stills_dir and not args.filmstrip and not args.mp4:
        print("错误: 请至少指定 --sheet、--stills-dir、--filmstrip 或 --mp4 之一", file=sys.stderr)
        sys.exit(2)

    if not os.path.isdir(args.project):
        print(f"错误: 工程目录不存在 '{args.project}'", file=sys.stderr)
        sys.exit(2)
    if args.manifest and not os.path.isfile(args.manifest):
        print(f"错误: 找不到指定的 manifest 文件 '{args.manifest}'", file=sys.stderr)
        sys.exit(2)
    if args.audio and not os.path.isfile(args.audio):
        print(f"错误: 找不到指定的音频文件 '{args.audio}'", file=sys.stderr)
        sys.exit(2)
    if args.mp4 and (args.width % 2 != 0 or args.height % 2 != 0):
        print(f"错误: H.264 MP4 宽高必须为偶数，当前为 {args.width}x{args.height}", file=sys.stderr)
        sys.exit(2)

    ffmpeg = None
    if args.mp4:
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            print("错误: 未检测到 ffmpeg，无法混流导出 MP4。", file=sys.stderr)
            sys.exit(2)
        if args.audio:
            preflight_audio_for_mp4(ffmpeg, args.audio)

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

        # 读取页面能力与实际 FPS（若未传 manifest 则尝试回退到页面 getState/getScenes）
        manifest_fps = 60
        scenes = []
        if args.manifest:
            manifest_fps, scenes = parse_manifest(args.manifest)
        else:
            page_meta = cdp.call(
                "Runtime.evaluate",
                {
                    "expression": "({ fps: (window.__PV_DEBUG__.getState && window.__PV_DEBUG__.getState().fps) || 60, scenes: (window.__PV_DEBUG__.getScenes && window.__PV_DEBUG__.getScenes()) || [] })",
                    "returnByValue": True,
                },
            ).get("result", {}).get("value", {})
            if isinstance(page_meta, dict):
                manifest_fps = int(page_meta.get("fps") or 60)
                if isinstance(page_meta.get("scenes"), list):
                    scenes = page_meta["scenes"]

        max_frame = 0
        if scenes:
            last = scenes[-1]
            max_frame = int(
                last.get("endFrame")
                if last.get("endFrame") is not None
                else round(float(last.get("endSec", 0)) * manifest_fps)
            )

        selected_scenes = scenes
        if args.scenes and scenes:
            want = {x.strip() for x in args.scenes.split(",") if x.strip()}
            selected_scenes = [s for s in scenes if s.get("id") in want]
            if not selected_scenes:
                print(f"错误: --scenes '{args.scenes}' 未匹配到任何场景 ID", file=sys.stderr)
                sys.exit(1)

        # 构造目标单帧清单（供 --sheet 和/或 --stills-dir 共同使用）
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
        elif (args.sheet or args.stills_dir) and selected_scenes:
            for s in selected_scenes:
                sid = s.get("id", "S")
                sf = int(s.get("startFrame") if s.get("startFrame") is not None else round(float(s.get("startSec", 0)) * manifest_fps))
                ef = int(s.get("endFrame") if s.get("endFrame") is not None else round(float(s.get("endSec", 0)) * manifest_fps))
                in_f = max(sf, min(ef - 1, sf + 6))
                mid_f = max(sf, min(ef - 1, int(round((sf + ef) * 0.5))))
                targets.append((f"{sid} IN (F{in_f})", float(in_f)))
                targets.append((f"{sid} MID (F{mid_f})", float(mid_f)))

        # 1) 高清联络表 (--sheet) 与/或 1:1 全尺寸单帧保存 (--stills-dir)
        if args.sheet or args.stills_dir:
            if not targets:
                print("错误: 没有可截取的目标帧（请传 --frames 或有效的 --manifest/--scenes）", file=sys.stderr)
                sys.exit(1)

            preexisting_stills: set[str] = set()
            if args.stills_dir:
                os.makedirs(args.stills_dir, exist_ok=True)
                preexisting_stills = {
                    os.path.normcase(fn) for fn in os.listdir(args.stills_dir) if fn.lower().endswith(".png")
                }

            captured_items: list[tuple[str, str]] = []
            for idx, (lbl, f) in enumerate(targets):
                safe_lbl = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in lbl)
                out_dir = args.stills_dir if args.stills_dir else tmp_dir
                png_p = os.path.join(out_dir, f"{idx:03d}_{safe_lbl}.png")
                capture_frame_png(cdp, f, png_p)
                captured_items.append((lbl, png_p))

            if args.stills_dir:
                stale_stills = sorted(
                    preexisting_stills - {os.path.normcase(os.path.basename(p)) for _, p in captured_items}
                )
                if stale_stills:
                    print(
                        f"[WARN] 输出目录 '{args.stills_dir}' 残留 {len(stale_stills)} 个前次遗留 PNG，注意避免新旧帧混淆",
                        file=sys.stderr,
                    )
                print(f"1:1 全尺寸单帧已保存 ({len(captured_items)} 张): {args.stills_dir}")

            if args.sheet:
                # 最多每页 9 格，超出自动分页输出，绝不静默截断丢镜
                per_page = 9
                pages = [captured_items[i : i + per_page] for i in range(0, len(captured_items), per_page)]
                stem, ext = os.path.splitext(args.sheet)
                ext = ext or ".png"
                single_sheet_path = f"{stem}{ext}"
                single_sheet_name = os.path.basename(single_sheet_path)
                sheet_dir = os.path.dirname(os.path.abspath(single_sheet_path))
                sheet_base = os.path.basename(stem)
                if os.path.isdir(sheet_dir):
                    expected = {
                        os.path.normcase(single_sheet_name if len(pages) == 1 else f"{sheet_base}_p{pi}{ext}")
                        for pi in range(1, len(pages) + 1)
                    }
                    sheet_base_nc = os.path.normcase(sheet_base)
                    ext_nc = os.path.normcase(ext)
                    single_nc = os.path.normcase(single_sheet_name)
                    stale = []
                    for fn in sorted(os.listdir(sheet_dir)):
                        fn_nc = os.path.normcase(fn)
                        if fn_nc in expected:
                            continue
                        is_paginated = (
                            fn_nc.startswith(f"{sheet_base_nc}_p")
                            and fn_nc.endswith(ext_nc)
                            and fn_nc[len(sheet_base_nc) + 2 : -len(ext_nc)].isdigit()
                        )
                        if fn_nc == single_nc or is_paginated:
                            stale.append(fn)
                    if stale:
                        print(f"[WARN] 检测到前次同名联络表残留 {stale}，注意避免混淆新旧分页", file=sys.stderr)
                for pi, page_items in enumerate(pages, 1):
                    out_p = single_sheet_path if len(pages) == 1 else f"{stem}_p{pi}{ext}"
                    cols = 2 if len(page_items) <= 4 else 3
                    build_grid_sheet(page_items, out_p, cell_w=800, cols=cols)
                    print(f"高清联络表已生成 ({len(page_items)} 格, 单格 800px 宽): {out_p}")

        # 2) 转场 [-2, 0, +2, +10] 连帧条 (--filmstrip)
        if args.filmstrip:
            cut_points = []
            if selected_scenes:
                for s in selected_scenes:
                    sf = int(s.get("startFrame") if s.get("startFrame") is not None else round(float(s["startSec"]) * manifest_fps))
                    if sf > 0:
                        cut_points.append((s.get("id", "CUT"), sf))
            if not cut_points and args.frames:
                for idx, tok in enumerate(args.frames.split(",")):
                    tok = tok.strip()
                    if not tok:
                        continue
                    f_val = int(round(float(tok.split(":", 1)[0])))
                    cut_points.append((f"CUT{idx+1}", f_val))

            if not cut_points:
                print("错误: --filmstrip 未找到有效转场切点（注意首镜 F0 无前驱帧）", file=sys.stderr)
                sys.exit(1)

            strip_items = []
            for c_idx, (sid, sf) in enumerate(cut_points):
                safe_sid = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in str(sid))
                for delta in (-2, 0, 2, 10):
                    raw_f = sf + delta
                    clamped_f = max(0, raw_f)
                    if max_frame > 0:
                        clamped_f = min(max_frame - 1, clamped_f)
                    png_p = os.path.join(tmp_dir, f"strip_{c_idx:03d}_{safe_sid}_{delta:+d}.png")
                    capture_frame_png(cdp, float(clamped_f), png_p)
                    strip_items.append((f"{sid} {delta:+d}F (F{clamped_f})", png_p))
            strip_out = args.filmstrip if os.path.splitext(args.filmstrip)[1] else args.filmstrip + ".png"
            build_grid_sheet(strip_items, strip_out, cell_w=480, cols=4)
            print(f"转场连帧条已生成 ({len(cut_points)} 个切点): {strip_out}")

        # 3) 带原声 MP4 (--mp4)
        if args.mp4:
            mp4_out = args.mp4 if os.path.splitext(args.mp4)[1] else args.mp4 + ".mp4"
            start_sec = 0.0 if args.full else args.start
            end_sec = args.end
            if args.full and scenes:
                last = scenes[-1]
                end_sec = float(
                    last.get("endSec")
                    if last.get("endSec") is not None
                    else float(last.get("endFrame", 0)) / float(manifest_fps)
                )
            if end_sec <= start_sec:
                print("错误: MP4 导出区间无效（请传 --start/--end 或 --full 搭配 manifest/getScenes）", file=sys.stderr)
                sys.exit(2)

            dur = end_sec - start_sec
            has_seek_time = bool(
                cdp.call(
                    "Runtime.evaluate",
                    {"expression": "typeof window.__PV_DEBUG__.seekTime === 'function'", "returnByValue": True},
                )
                .get("result", {})
                .get("value")
            )

            total_out_frames = max(1, int(round(dur * args.fps)))
            seq_dir = os.path.join(tmp_dir, "mp4_seq")
            os.makedirs(seq_dir, exist_ok=True)

            for k in range(total_out_frames):
                t_sec = start_sec + (k / float(args.fps))
                val = t_sec if has_seek_time else (t_sec * manifest_fps)
                capture_frame_png(
                    cdp,
                    val,
                    os.path.join(seq_dir, f"frame_{k:05d}.png"),
                    use_time=has_seek_time,
                )

            os.makedirs(os.path.dirname(os.path.abspath(mp4_out)), exist_ok=True)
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

            audio_ok = bool(args.audio)
            use_apad = False
            if audio_ok:
                audio_dur = probe_media_duration(args.audio)
                if audio_dur is not None:
                    if start_sec >= audio_dur - 0.02:
                        print(
                            f"[WARN] 起始时间 {start_sec:.2f}s 已超出音频总长 {audio_dur:.2f}s，将自动补静音轨以保护视频完整",
                            file=sys.stderr,
                        )
                        cmd.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
                    else:
                        if start_sec + dur > audio_dur:
                            print(
                                f"[WARN] 音频余长 {audio_dur - start_sec:.2f}s 短于视频 {dur:.2f}s，尾部自动 apad 补静音防视频腰斩",
                                file=sys.stderr,
                            )
                            use_apad = True
                        cmd.extend(["-ss", f"{start_sec:.3f}", "-t", f"{dur:.3f}", "-i", args.audio])
                else:
                    cmd.extend(["-ss", f"{start_sec:.3f}", "-t", f"{dur:.3f}", "-i", args.audio])

            cmd.extend(["-t", f"{dur:.3f}"])
            if use_apad:
                cmd.extend(["-af", "apad"])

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
            if audio_ok:
                cmd.extend(["-c:a", "aac", "-b:a", "192k"])
            cmd.append(mp4_out)

            subprocess.run(cmd, check=True)
            v_streams = probe_video_stream_count(mp4_out)
            if not os.path.isfile(mp4_out) or os.path.getsize(mp4_out) < 1024 or (v_streams is not None and v_streams < 1):
                print(f"错误: 生成的 MP4 无有效视频流或已损坏 '{mp4_out}'", file=sys.stderr)
                sys.exit(1)

            print(f"预览/成片 MP4 已生成 ({args.width}x{args.height} @ {args.fps}fps, {dur:.2f}s): {mp4_out}")

    finally:
        if cdp:
            cdp.close()
        _kill_browser_tree(proc, user_data)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        httpd.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    main()
