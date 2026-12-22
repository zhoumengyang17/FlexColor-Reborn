"""真实浏览器 UI 冒烟测试（Edge headless + CDP，纯标准库实现）。

用法：
    python tools/ui_smoke.py --server http://127.0.0.1:8765 --out assets/screenshots

流程：打开工作台 → 截图 → 切换预设 → 拖动高光滑块 → 自动色阶 → 重置 →
经典菜单栏 / 五个工具窗（截图）/ 缩放 / 裁切虚线 / 8-bit 数值框 / 模式切换 / 848 固件校验 →
模拟 Flextight 848 扫描（截图）→ 关于对话框（截图），并断言页面状态与服务端
/api/state 一致、页面无 JS 异常。退出码 0 表示全部通过。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fcr import __version__  # noqa: E402

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]


# ---------------------------------------------------------------------------
# 极简 WebSocket 客户端（仅用于本机 CDP）
# ---------------------------------------------------------------------------

class WebSocket:
    def __init__(self, url: str, timeout: float = 30.0):
        u = urllib.parse.urlparse(url)
        self.host = u.hostname or "127.0.0.1"
        self.port = u.port or 80
        self.sock = socket.create_connection((self.host, self.port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.buf = bytearray()
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        path = u.path + (("?" + u.query) if u.query else "")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        header = b""
        while b"\r\n\r\n" not in header:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket 握手失败：连接被关闭")
            header += chunk
        head, _, rest = header.partition(b"\r\n\r\n")
        self.buf.extend(rest)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError(f"WebSocket 握手失败：{head[:120]!r}")

    def _read_exact(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("WebSocket 连接已关闭")
            self.buf.extend(chunk)
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def send(self, text: str) -> None:
        payload = text.encode("utf-8")
        header = bytearray([0x81])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _send_control(self, opcode: int, payload: bytes = b"") -> None:
        header = bytearray([0x80 | opcode])
        header.append(0x80 | len(payload))
        mask = os.urandom(4)
        header += mask
        self.sock.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def recv(self) -> str:
        chunks: list[bytes] = []
        while True:
            b1, b2 = self._read_exact(2)
            fin = (b1 & 0x80) != 0
            opcode = b1 & 0x0F
            masked = (b2 & 0x80) != 0
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else None
            data = self._read_exact(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x9:  # ping
                self._send_control(0xA, data)
                continue
            if opcode == 0xA:  # pong
                continue
            if opcode == 0x8:
                raise ConnectionError("WebSocket 收到关闭帧")
            chunks.append(data)
            if fin:
                return b"".join(chunks).decode("utf-8", errors="replace")

    def close(self) -> None:
        try:
            self._send_control(0x8)
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


class CDP:
    def __init__(self, ws_url: str):
        self.ws = WebSocket(ws_url)
        self.next_id = 1
        self.events: list[dict] = []

    def call(self, method: str, params: dict | None = None, timeout: float = 60.0):
        mid = self.next_id
        self.next_id += 1
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} 失败：{msg['error']}")
                return msg.get("result", {})
            self.events.append(msg)
        raise TimeoutError(f"CDP {method} 超时")

    def js(self, expr: str, await_promise: bool = True):
        r = self.call("Runtime.evaluate", {
            "expression": expr, "returnByValue": True, "awaitPromise": await_promise,
        })
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            desc = (d.get("exception") or {}).get("description") or d.get("text") or str(d)
            raise RuntimeError(f"页面 JS 异常：{desc}")
        return (r.get("result") or {}).get("value")

    def screenshot(self, path: Path) -> None:
        r = self.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(r["data"]))

    def close(self) -> None:
        self.ws.close()


# ---------------------------------------------------------------------------
# 测试辅助
# ---------------------------------------------------------------------------

def find_edge() -> str:
    for c in EDGE_CANDIDATES:
        if os.path.exists(c):
            return c
    raise SystemExit("找不到 Edge/Chrome，可执行文件不存在")


def free_port(start: int = 9333) -> int:
    for p in range(start, start + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise SystemExit("找不到空闲的远程调试端口")


def wait_http(url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(0.2)
    raise SystemExit(f"等待 {url} 超时：{last}")


def post_json(url: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def current_corr(st: dict) -> dict:
    return st["settings"]["ImageSettings"][st["settings"]["CurrentIx"]]["ImageCorrection"]


class Runner:
    def __init__(self, server: str, out_dir: Path):
        self.server = server.rstrip("/")
        self.out_dir = out_dir
        self.checks: list[dict] = []
        self.shots: list[str] = []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(("  [PASS] " if ok else "  [FAIL] ") + name + (f" — {detail}" if detail else ""))

    def wait_js(self, cdp: CDP, expr: str, timeout: float = 20.0, interval: float = 0.15):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                v = cdp.js(expr)
                if v:
                    return v
            except Exception as exc:  # noqa: BLE001
                last = exc
            time.sleep(interval)
        raise TimeoutError(f"等待条件超时：{expr}（{last}）")

    def get_state(self) -> dict:
        with urllib.request.urlopen(self.server + "/api/state", timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def wait_state(self, pred, timeout: float = 20.0) -> dict:
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                st = self.get_state()
                last = st
                if pred(st):
                    return st
            except Exception as exc:  # noqa: BLE001
                last = exc
            time.sleep(0.15)
        raise TimeoutError(f"等待服务端状态超时：{last}")

    def shot(self, cdp: CDP, filename: str) -> None:
        p = self.out_dir / filename
        cdp.screenshot(p)
        self.shots.append(str(p))
        print(f"  [SHOT] {p} ({p.stat().st_size // 1024} KB)")

    def run(self) -> int:
        edge = find_edge()
        port = free_port()
        profile = tempfile.mkdtemp(prefix="fcr_ui_smoke_")
        proc = None
        cdp = None
        try:
            args = [
                edge, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                "--disable-background-networking", "--disable-sync",
                "--force-device-scale-factor=1", "--window-size=1600,1000",
                f"--remote-debugging-port={port}", "--remote-allow-origins=*",
                f"--user-data-dir={profile}", "about:blank",
            ]
            proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            wait_http(f"http://127.0.0.1:{port}/json/version")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as resp:
                targets = json.loads(resp.read().decode("utf-8"))
            pages = [t for t in targets if t.get("type") == "page"]
            if not pages:
                raise SystemExit("Edge 没有可用的 page target")
            ws_url = pages[0]["webSocketDebuggerUrl"]
            cdp = CDP(ws_url)
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Emulation.setDeviceMetricsOverride", {
                "width": 1600, "height": 1000, "deviceScaleFactor": 1, "mobile": False,
            })
            cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": (
                "window.__fcrErrors = [];"
                "window.addEventListener('error', e => window.__fcrErrors.push(String(e.message || e.error)));"
                "window.addEventListener('unhandledrejection', e => window.__fcrErrors.push('unhandledrejection: ' + String(e.reason)));"
            )})
            # 让 UI 冒烟始终从确定的初始状态开始：清空图库 → 打开演示 3F 并重置为原设置
            demo = Path(__file__).resolve().parent.parent / "examples" / "demo_848.fff"
            try:
                post_json(self.server + "/api/library/clear", {})
                post_json(self.server + "/api/open", {"path": str(demo)})
                post_json(self.server + "/api/reset", {})
                post_json(self.server + "/api/theme", {"mode": "light"})
                # 清理此前中断的冒烟运行可能残留的同名测试卷
                for _r in self.get_state().get("density_rolls", []):
                    if _r.get("name") == "UI 自动验收卷":
                        post_json(self.server + "/api/density/roll/delete", {"id": _r["id"]})
            except Exception as exc:  # noqa: BLE001
                print(f"  [WARN] 预置初始状态失败（继续）：{exc}")
            cdp.call("Page.navigate", {"url": self.server + "/"})
            self.wait_js(cdp, "document.readyState === 'complete'")
            self.wait_js(cdp, "document.querySelectorAll('#preset-grid .preset-chip').length >= 7")
            self.wait_js(cdp, "document.querySelector('#img-developed').complete && document.querySelector('#img-developed').naturalWidth > 100")
            self.wait_js(cdp, "document.querySelector('#status-rev').textContent.trim() !== 'rev 0'", timeout=30)
            time.sleep(0.6)

            # 1) 初始工作台
            info = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              return {
                title: document.title,
                footer: q('.left-foot').textContent.replace(/\\s+/g, ' ').trim(),
                name: q('#stage-file-name').textContent.trim(),
                dims: q('#fact-dims').textContent.trim(),
                dpi: q('#fact-dpi').textContent.trim(),
                src: q('#fact-settings-src').textContent.trim(),
                preset: q('#preset-state').textContent.trim(),
                rev: q('#status-rev').textContent.trim(),
                chips: [...document.querySelectorAll('#preset-grid .preset-chip')].map(b => b.dataset.preset || b.textContent.trim().slice(0, 8)),
                activeChip: (q('#preset-grid .preset-chip.active') || {}).dataset ? q('#preset-grid .preset-chip.active').dataset.preset : null,
                developedW: q('#img-developed').naturalWidth,
                classic: document.body.classList.contains('classic-ui'),
                modern: document.body.classList.contains('modern-ui'),
                commandbar: !!q('#commandbar') && q('#commandbar').offsetHeight >= 28,
                cmdButtons: ['#btn-import', '#btn-import-folder', '#btn-batch-auto', '#btn-batch-export', '#btn-export-top']
                  .filter(s => { const b = q(s); return b && b.offsetParent !== null; }),
                fsCount: (q('#fs-count')?.textContent || '').trim(),
                fsItems: document.querySelectorAll('#filmstrip-track .fs-item').length,
                fsVisible: !!q('#filmstrip') && q('#filmstrip').offsetHeight > 60,
                cbName: (q('#cb-file-name')?.textContent || '').trim(),
                panelBg: getComputedStyle(q('.left-panel')).backgroundColor,
                errs: window.__fcrErrors.slice(),
              };
            })()""")
            self.check("页面标题正确", info["title"] == "FlexColor Reborn · 3F 显影工作台", info["title"])
            self.check(f"界面版本统一为 v{__version__}", __version__ in info["footer"], info["footer"])
            self.check("经典 FlexColor 主题与命令栏已启用", info["classic"] and not info["modern"]
                       and info["commandbar"] and len(info["cmdButtons"]) == 5
                       and info["panelBg"] == "rgb(240, 240, 240)",
                       f"classic={info['classic']} modern={info['modern']} cmd={info['cmdButtons']} bg={info['panelBg']}")
            self.check("胶片图库显示当前照片", info["fsVisible"] and info["fsCount"] == "1 张"
                       and info["fsItems"] == 1 and info["cbName"] == "demo_848.fff",
                       f"{info['fsCount']} / items={info['fsItems']} / {info['cbName']}")
            self.check("已加载演示 3F", info["name"] == "demo_848.fff" and info["dims"].startswith("2244")
                       and info["dpi"].startswith("950"), f"{info['name']} / {info['dims']} / {info['dpi']}")
            self.check("预设芯片渲染 7 个", len(info["chips"]) == 7, ",".join(map(str, info["chips"])))
            self.check("初始预设为正片·标准", info["preset"].startswith("正片"), info["preset"])
            self.check("显影预览图已加载", info["developedW"] >= 1000, f"naturalWidth={info['developedW']}")
            st0 = self.get_state()
            rev0 = st0["preview_rev"]
            self.shot(cdp, "01_workbench.png")
            # 1b) 打开对话框：本地浏览 / 浏览器上传 / 拖放提示
            cdp.js("document.querySelector('#btn-open').click()")
            self.wait_js(cdp, "!document.querySelector('#modal-open').classList.contains('hidden')")
            open_ui = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              const b = q('#open-browse-btn'); const u = q('#open-upload-input'); const f = q('#open-folder-btn');
              return {
                browse: !!b && b.offsetParent !== null && !b.disabled,
                folder: !!f && f.offsetParent !== null && !f.disabled,
                upload: !!u && u.type === 'file' && /\\.fff/i.test(u.accept || '') && /\\.tif/i.test(u.accept || '')
                  && u.multiple,
                browseText: b ? b.textContent.replace(/\\s+/g, ' ').trim() : '',
                hint: (q('#modal-open .import-drop-hint')?.textContent || ''),
                overlay: !!q('#drop-overlay'),
                hasPath: !!q('#open-path-input'),
              };
            })()""")
            self.check("导入对话框提供多选浏览 / 文件夹 / 上传 / 拖放 / 路径",
                       open_ui["browse"] and open_ui["folder"] and open_ui["upload"] and open_ui["overlay"]
                       and open_ui["hasPath"] and "拖" in open_ui["hint"]
                       and "多选" in open_ui["browseText"],
                       open_ui)
            self.shot(cdp, "15_open_dialog.png")
            cdp.js("document.querySelector('#modal-open').querySelector('[data-close]').click()")
            self.wait_js(cdp, "document.querySelector('#modal-open').classList.contains('hidden')")
            errs_open = cdp.js("window.__fcrErrors.slice()")
            self.check("打开导入对话框无 JS 异常", not errs_open, errs_open)

            # 1c) 真实浏览器上传：通过隐藏 file input 选择 demo_848.fff
            cdp.call("DOM.enable")
            dom = cdp.call("DOM.getDocument", {"depth": 1})
            qnode = cdp.call("DOM.querySelector", {"nodeId": dom["root"]["nodeId"], "selector": "#open-upload-input"})
            cdp.call("DOM.setFileInputFiles", {"nodeId": qnode["nodeId"], "files": [str(demo)]})
            st_up = self.wait_state(
                lambda s: (s.get("file") or {}).get("name") == demo.name
                and "/imports/" in ((s.get("file") or {}).get("path") or "").replace("\\", "/"),
                timeout=60)
            self.check("浏览器上传 3F 自动落盘到 out/imports 并打开",
                       st_up["preview_size"] == [1400, 1050] and st_up["file"]["width"] == 2244,
                       f"{st_up['file']['path']} · {st_up['preview_size']}")
            self.wait_js(cdp, "document.querySelector('#modal-open').classList.contains('hidden')")
            errs_up = cdp.js("window.__fcrErrors.slice()")
            self.check("浏览器上传导入无 JS 异常", not errs_up, errs_up)
            # 恢复项目内置 demo，释放 out/imports 文件句柄后清理上传副本
            try:
                post_json(self.server + "/api/library/clear", {})
            except Exception:
                pass
            post_json(self.server + "/api/open", {"path": str(demo)})
            post_json(self.server + "/api/reset", {})
            cdp.call("Page.navigate", {"url": self.server + "/"})
            self.wait_js(cdp, "document.readyState === 'complete'")
            self.wait_js(cdp, "document.querySelectorAll('#preset-grid .preset-chip').length >= 7")
            self.wait_js(cdp, "document.querySelector('#img-developed').complete && document.querySelector('#img-developed').naturalWidth > 100")
            self.wait_js(cdp, "document.querySelector('#status-rev').textContent.trim() !== 'rev 0'", timeout=30)
            time.sleep(0.4)
            try:
                Path(st_up["file"]["path"]).unlink()
            except Exception:
                pass
            st0 = self.get_state()
            rev0 = st0["preview_rev"]

            # 2) 切换预设：正片·胶片感
            cdp.js("document.querySelectorAll('#preset-grid .preset-chip')[1].click()")
            self.wait_js(cdp, "document.querySelector('#preset-state').textContent.includes('胶片感')")
            self.wait_js(cdp, f"document.querySelector('#status-rev').textContent.trim() === 'rev {rev0 + 1}'")
            self.wait_js(cdp, "document.querySelector('#img-developed').complete && document.querySelector('#img-developed').naturalWidth > 100")
            time.sleep(0.3)
            st1 = self.get_state()
            self.check("点击预设切换 active_preset=film_look", st1["active_preset"] == "film_look", st1["active_preset"])
            self.check("切换预设后预览 rev 自增", st1["preview_rev"] == rev0 + 1, f"{rev0} -> {st1['preview_rev']}")
            self.shot(cdp, "02_preset_filmlook.png")

            # 3) 拖动高光滑块到 12000（真实 input/change 事件）
            cdp.js("""(() => {
              const el = document.querySelector('#s-highlight');
              el.value = '12032';
              el.dispatchEvent(new Event('input', {bubbles: true}));
              el.dispatchEvent(new Event('change', {bubbles: true}));
            })()""")
            self.wait_js(cdp, "document.querySelector('#s-highlight').closest('.param').querySelector('.val').textContent.trim() === '12032'")
            self.wait_js(cdp, f"document.querySelector('#status-rev').textContent.trim() === 'rev {rev0 + 2}'", timeout=15)
            st2 = self.get_state()
            sl2 = st2["settings"]["ImageSettings"][st2["settings"]["CurrentIx"]]["ImageCorrection"]
            self.check("高光滑块 12032 写入服务端设置", int(sl2["Highlight"][0]) == 12032, str(sl2["Highlight"]))
            self.check("滑块改动后预设变为 custom", st2["active_preset"] == "custom", st2["active_preset"])

            # 4) 自动色阶
            cdp.js("document.querySelector('#btn-autolevels').click()")
            self.wait_js(cdp, f"document.querySelector('#status-rev').textContent.trim() === 'rev {rev0 + 3}'", timeout=15)
            st3 = self.get_state()
            sl3 = st3["settings"]["ImageSettings"][st3["settings"]["CurrentIx"]]["ImageCorrection"]
            self.check("自动色阶改变了 Shadow/Highlight",
                       sl3["Shadow"] != sl2["Shadow"] or sl3["Highlight"] != sl2["Highlight"],
                       f"Shadow={sl3['Shadow'][0]} Highlight={sl3['Highlight'][0]}")
            self.check("自动色阶后预设变为 custom", st3["active_preset"] == "custom", st3["active_preset"])

            # 5) 重置为原设置
            cdp.js("document.querySelector('#btn-reset').click()")
            self.wait_js(cdp, f"document.querySelector('#status-rev').textContent.trim() === 'rev {rev0 + 4}'", timeout=15)
            st4 = self.get_state()
            self.check("重置后预设回到 positive", st4["active_preset"] == "positive", st4["active_preset"])
            self.check("重置后 Highlight 回到 14400",
                       int(st4["settings"]["ImageSettings"][0]["ImageCorrection"]["Highlight"][0]) == 14400,
                       str(st4["settings"]["ImageSettings"][0]["ImageCorrection"]["Highlight"]))

            # 5a) Cineon 密度域去色罩：预设 / 启用 / Fit / 吸管 / 自动对齐 / 滑条 / 输出空间 / 同卷 / 帮助
            cdp.js("document.querySelector('#preset-grid .preset-chip[data-preset=\"density_negative\"]').click()")
            st_den0 = self.wait_state(lambda s: bool(s.get("density", {}).get("enabled")) and s["active_preset"] == "density_negative")
            cdp.js("document.querySelector('.tabs .tab[data-tab=\"density\"]').click()")
            self.wait_js(cdp, "document.querySelector('[data-panel=\"density\"]').offsetHeight > 0")
            self.wait_js(cdp, "document.querySelector('#density-status').textContent.includes('密度引擎')")
            self.wait_js(cdp, "document.querySelector('#density-codes').textContent.includes('95') && document.querySelector('#density-codes').textContent.includes('685')")
            self.wait_js(cdp, "document.querySelector('#density-waveform').toDataURL().length > 3000")
            self.wait_js(cdp, "document.querySelector('#density-curves').toDataURL().length > 3000")
            den_ui = cdp.js("""(() => ({
              status: document.querySelector('#density-status').textContent.trim(),
              space: document.querySelector('#density-space-pill').textContent.trim(),
              codes: document.querySelector('#density-codes').textContent.replace(/\\s+/g, ' ').trim(),
              diag: document.querySelector('#density-diag').textContent.replace(/\\s+/g, ' ').trim().slice(0, 140),
              tabs: document.querySelectorAll('.tabs .tab').length,
              slider: document.querySelector('#d-master-shift').value,
              panelScroll: document.querySelector('[data-panel="density"]').scrollHeight > 300,
            }))()""")
            self.check("密度预设自动对齐：片基→95 / 白场→685 且曲线与波形已绘制",
                       "密度引擎" in den_ui["status"] and "95" in den_ui["codes"] and "685" in den_ui["codes"]
                       and "对齐残差" in den_ui["diag"] and den_ui["panelScroll"],
                       f"{den_ui['status']} · {den_ui['diag'][:70]}")
            self.check("去色罩工具窗接入经典六标签界面", den_ui["tabs"] >= 6, f"tabs={den_ui['tabs']}")
            time.sleep(0.35)
            self.shot(cdp, "13_density.png")

            cdp.js("document.querySelector('#density-enabled').click()")
            st_den_off = self.wait_state(lambda s: not s.get("density", {}).get("enabled"))
            cdp.js("document.querySelector('#density-enabled').click()")
            st_den_on = self.wait_state(lambda s: bool(s.get("density", {}).get("enabled")))
            self.check("密度引擎勾选开关可关闭并重新启用",
                       st_den0["density"]["enabled"] and not st_den_off["density"]["enabled"]
                       and st_den_on["density"]["enabled"]
                       and max(st_den_on["density"]["base_codes"]) - 95 < 0.6,
                       f"off={st_den_off['density']} / on.base={st_den_on['density']['base_codes']}")

            cdp.js("document.querySelector('#density-fit').click()")
            st_fit_off = self.wait_state(lambda s: s.get("density", {}).get("enabled") and s["density"].get("fit") is False)
            self.check("取消 FitToCineonBase：片基/白场回到 0–1023",
                       max(st_fit_off["density"]["base_codes"]) < 2 and min(st_fit_off["density"]["white_codes"]) > 1020,
                       f"base={st_fit_off['density']['base_codes']} white={st_fit_off['density']['white_codes']}")
            cdp.js("document.querySelector('#density-fit').click()")
            st_fit_on = self.wait_state(lambda s: s["density"].get("fit") is True and abs(s["density"]["base_codes"][0] - 95) < 0.6)
            self.check("重新勾选 FitToCineonBase：片基 95 / 白场 685 恢复",
                       max(abs(c - 95) for c in st_fit_on["density"]["base_codes"]) < 0.6
                       and max(abs(c - 685) for c in st_fit_on["density"]["white_codes"]) < 0.6,
                       f"base={st_fit_on['density']['base_codes']}")

            # 吸管：点选片基与白场（真实 canvas-wrap 捕获点击）
            cdp.js("document.querySelector('#density-pick-base').click()")
            self.wait_js(cdp, "document.body.classList.contains('density-picking')")
            cdp.js("""(() => {
              const img = document.querySelector('#img-developed');
              const r = img.getBoundingClientRect();
              document.querySelector('#canvas-wrap').dispatchEvent(new MouseEvent('click', {
                bubbles: true, clientX: r.left + r.width * 0.92, clientY: r.top + r.height * 0.08,
              }));
            })()""")
            st_pick = self.wait_state(lambda s: bool(current_corr(s).get("DensityCorrection", {}).get("HasBase")))
            cdp.js("document.querySelector('#density-pick-white').click()")
            self.wait_js(cdp, "document.body.classList.contains('density-picking')")
            cdp.js("""(() => {
              const img = document.querySelector('#img-developed');
              const r = img.getBoundingClientRect();
              document.querySelector('#canvas-wrap').dispatchEvent(new MouseEvent('click', {
                bubbles: true, clientX: r.left + r.width * 0.5, clientY: r.top + r.height * 0.5,
              }));
            })()""")
            st_pick2 = self.wait_state(lambda s: bool(current_corr(s).get("DensityCorrection", {}).get("HasWhite")))
            self.check("画面吸管取样：记录片基/白场并重算 95/685",
                       st_pick2["density"]["enabled"] and bool(current_corr(st_pick2)["DensityCorrection"].get("HasBase"))
                       and bool(current_corr(st_pick2)["DensityCorrection"].get("HasWhite")),
                       f"RawBase={current_corr(st_pick2)['DensityCorrection'].get('RawBase')}")

            cdp.js("document.querySelector('#density-auto').click()")
            st_auto = self.wait_state(lambda s: s["density"].get("enabled") and not current_corr(s).get("DensityCorrection", {}).get("HasBase")
                                      and abs(s["density"]["base_codes"][0] - 95) < 0.6)
            self.check("自动对齐清除手动取样并重新贴合 95–685",
                       not current_corr(st_auto).get("DensityCorrection", {}).get("HasBase")
                       and not current_corr(st_auto).get("DensityCorrection", {}).get("HasWhite"),
                       f"base={st_auto['density']['base_codes']} white={st_auto['density']['white_codes']}")

            # 灰点吸管（自动对齐后）：点画面中心中间调 → 记录 GrayPoint、标记可见、三通道中性；清除后保留自动锚点
            cdp.js("document.querySelector('#density-pick-gray').click()")
            self.wait_js(cdp, "document.body.classList.contains('density-picking')")
            cdp.js("""(() => {
              const img = document.querySelector('#img-developed');
              const r = img.getBoundingClientRect();
              document.querySelector('#canvas-wrap').dispatchEvent(new MouseEvent('click', {
                bubbles: true, clientX: r.left + r.width * 0.5, clientY: r.top + r.height * 0.5,
              }));
            })()""")
            st_gray = self.wait_state(lambda s: bool(current_corr(s).get("DensityCorrection", {}).get("HasGrayPoint"))
                                       and bool(s.get("density", {}).get("gray", {}).get("enabled")))
            self.wait_js(cdp, "!document.querySelector('#gray-marker').hidden && document.querySelector('#density-gray-status').textContent.includes('灰点：')")
            gray_ui = cdp.js("""(() => ({
              status: document.querySelector('#density-gray-status').textContent.trim(),
              markerHidden: document.querySelector('#gray-marker').hidden,
              markerLeft: document.querySelector('#gray-marker').style.left,
              markerTop: document.querySelector('#gray-marker').style.top,
              clearDisabled: document.querySelector('#density-pick-clear-gray').disabled,
            }))()""")
            ginfo = st_gray["density"]["gray"]
            self.check("灰点吸管：点中间调灰后记录 GrayPoint、画面标记定位、三通道残差归零且增益非平凡",
                       bool(current_corr(st_gray)["DensityCorrection"].get("HasGrayPoint"))
                       and ginfo.get("enabled") and ginfo.get("balanced")
                       and ginfo.get("residual", 99) <= 2
                       and len(ginfo.get("gains") or []) == 3
                       and max(ginfo["gains"]) - min(ginfo["gains"]) > 0.05
                       and max(ginfo.get("before_rgb") or [0]) < 240
                       and "灰点：" in gray_ui["status"] and not gray_ui["markerHidden"]
                       and not gray_ui["clearDisabled"]
                       and gray_ui["markerLeft"] == "50%" and gray_ui["markerTop"] == "50%",
                       f"gray={ginfo} · ui={gray_ui['status'][:80]}")
            time.sleep(0.35)
            self.shot(cdp, "22_density_gray_point.png")

            # 灰点拖动实时预览：按住画面移动灰点 → 半分辨率预览实时刷新；松开回全分辨率并保持取样模式
            def mouse_ev(kind, x, y, buttons, modifiers=0):
                cdp.call("Input.dispatchMouseEvent", {
                    "type": kind, "x": x, "y": y,
                    "button": "left" if kind in ("mousePressed", "mouseReleased") else "none",
                    "buttons": buttons, "clickCount": 1 if kind != "mouseMoved" else 0,
                    "modifiers": modifiers,
                })

            drag_rect = cdp.js("""(() => { const r = document.querySelector('#img-developed').getBoundingClientRect();
              return {x: r.left, y: r.top, w: r.width, h: r.height}; })()""")
            sx = drag_rect["x"] + drag_rect["w"] * 0.5
            sy = drag_rect["y"] + drag_rect["h"] * 0.5
            mouse_ev("mouseMoved", sx, sy, 0)
            mouse_ev("mousePressed", sx, sy, 1)
            time.sleep(0.12)
            for fx, fy in ((0.52, 0.53), (0.55, 0.57)):
                mouse_ev("mouseMoved", drag_rect["x"] + drag_rect["w"] * fx,
                         drag_rect["y"] + drag_rect["h"] * fy, 1)
                time.sleep(0.18)
            st_live = self.wait_state(
                lambda s: abs((current_corr(s).get("DensityCorrection", {}).get("GrayPointXY") or [0, 0])[0] - 0.55) < 0.01
                and abs((current_corr(s).get("DensityCorrection", {}).get("GrayPointXY") or [0, 0])[1] - 0.57) < 0.01)
            self.wait_js(cdp, "document.querySelector('#img-developed').naturalWidth === 700")
            live_ui = cdp.js("""(() => ({
              dragging: document.body.classList.contains('gray-dragging'),
              markerLeft: document.querySelector('#gray-marker').style.left,
              markerTop: document.querySelector('#gray-marker').style.top,
              natW: document.querySelector('#img-developed').naturalWidth,
            }))()""")
            self.check("灰点拖动：按住移动实时刷新半分辨率预览、标记跟随且服务端灰点位置更新",
                       live_ui["dragging"] and live_ui["natW"] == 700
                       and abs(float(live_ui["markerLeft"].rstrip('%')) - 55.0) < 0.8
                       and abs(float(live_ui["markerTop"].rstrip('%')) - 57.0) < 0.8
                       and st_live["preview_rev"] > st_gray["preview_rev"],
                       f"ui={live_ui} rev={st_gray['preview_rev']}->{st_live['preview_rev']}")
            mouse_ev("mouseReleased", drag_rect["x"] + drag_rect["w"] * 0.55,
                     drag_rect["y"] + drag_rect["h"] * 0.57, 0)
            self.wait_js(cdp, "document.querySelector('#img-developed').naturalWidth === 1400")
            st_drag_done = self.wait_state(
                lambda s: s.get("preview_rev", 0) > st_live["preview_rev"]
                and abs((current_corr(s).get("DensityCorrection", {}).get("GrayPointXY") or [0, 0])[0] - 0.55) < 0.01)
            drag_ui = cdp.js("""(() => ({
              pickerActive: document.querySelector('#density-pick-gray').classList.contains('active'),
              picking: document.body.classList.contains('density-picking'),
              dragging: document.body.classList.contains('gray-dragging'),
              markerLeft: document.querySelector('#gray-marker').style.left,
              markerTop: document.querySelector('#gray-marker').style.top,
            }))()""")
            self.check("灰点拖动松开：回全分辨率并保持灰点取样模式，可继续点击或拖动",
                       drag_ui["pickerActive"] and drag_ui["picking"] and not drag_ui["dragging"]
                       and abs(float(drag_ui["markerLeft"].rstrip('%')) - 55.0) < 0.8
                       and drag_ui["markerTop"] == "57%"
                       and st_drag_done["preview_rev"] > st_live["preview_rev"],
                       f"ui={drag_ui} rev={st_drag_done['preview_rev']}")

            # 退出灰点取样模式后，直接拖动画面上的黄色十字标记同样实时预览
            cdp.js("document.querySelector('#density-pick-gray').click()")
            self.wait_js(cdp, "!document.body.classList.contains('density-picking')")
            marker_c = cdp.js("""(() => { const r = document.querySelector('#gray-marker').getBoundingClientRect();
              return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()""")
            mouse_ev("mouseMoved", marker_c["x"], marker_c["y"], 0)
            mouse_ev("mousePressed", marker_c["x"], marker_c["y"], 1)
            time.sleep(0.12)
            for fx, fy in ((0.51, 0.56), (0.48, 0.55)):
                mouse_ev("mouseMoved", drag_rect["x"] + drag_rect["w"] * fx,
                         drag_rect["y"] + drag_rect["h"] * fy, 1)
                time.sleep(0.18)
            self.wait_js(cdp, "document.querySelector('#img-developed').naturalWidth === 700")
            st_marker_live = self.wait_state(
                lambda s: abs((current_corr(s).get("DensityCorrection", {}).get("GrayPointXY") or [0, 0])[0] - 0.48) < 0.01)
            self.check("灰点标记直接拖动：无需开启吸管即可实时预览",
                       st_marker_live["preview_rev"] > st_drag_done["preview_rev"]
                       and not cdp.js("document.body.classList.contains('density-picking')"),
                       f"rev={st_drag_done['preview_rev']}->{st_marker_live['preview_rev']}")
            mouse_ev("mouseReleased", drag_rect["x"] + drag_rect["w"] * 0.48,
                     drag_rect["y"] + drag_rect["h"] * 0.55, 0)
            self.wait_js(cdp, "document.querySelector('#img-developed').naturalWidth === 1400", timeout=20)
            self.wait_state(lambda s: s.get("preview_rev", 0) > st_marker_live["preview_rev"])
            time.sleep(0.25)

            cdp.js("document.querySelector('#density-pick-clear-gray').click()")
            st_gray_clear = self.wait_state(lambda s: not current_corr(s).get("DensityCorrection", {}).get("HasGrayPoint")
                                            and not s.get("density", {}).get("gray", {}).get("enabled"))
            self.wait_js(cdp, "document.querySelector('#gray-marker').hidden && document.querySelector('#density-pick-clear-gray').disabled")
            self.check("清除灰点：移除灰点与标记，保留密度锚点与设置",
                       not current_corr(st_gray_clear)["DensityCorrection"].get("HasGrayPoint")
                       and max(abs(c - 95) for c in st_gray_clear["density"]["base_codes"]) < 0.6
                       and max(abs(c - 685) for c in st_gray_clear["density"]["white_codes"]) < 0.6
                       and st_gray_clear["density"]["gray"].get("enabled") is False,
                       f"base={st_gray_clear['density']['base_codes']} white={st_gray_clear['density']['white_codes']} gray={st_gray_clear['density']['gray']}")

            rev_before_slider = st_gray_clear["preview_rev"]
            cdp.js("""(() => {
              const el = document.querySelector('#d-master-shift');
              el.value = '0.05';
              el.dispatchEvent(new Event('input', {bubbles: true}));
              el.dispatchEvent(new Event('change', {bubbles: true}));
            })()""")
            st_slid = self.wait_state(lambda s: abs(float(current_corr(s).get("DensityCorrection", {}).get("MasterShift", 0)) - 0.05) < 0.001)
            self.wait_js(cdp, f"document.querySelector('#status-rev').textContent.trim() === 'rev {rev_before_slider + 1}'", timeout=20)
            self.check("主控 Shift 滑条写入密度设置并触发显影",
                       abs(st_slid["density"]["base_codes"][0] - (95 + 0.05 * 590)) < 3,
                       f"MasterShift=0.05 → base={st_slid['density']['base_codes']}")

            cdp.js("""(() => {
              const el = document.querySelector('#density-output-space');
              el.value = 'ARRI LogC3';
              el.dispatchEvent(new Event('change', {bubbles: true}));
            })()""")
            st_log = self.wait_state(lambda s: current_corr(s).get("DensityCorrection", {}).get("OutputSpace") == "ARRI LogC3"
                                     and s.get("density", {}).get("output_space") == "ARRI LogC3")
            self.wait_js(cdp, "document.querySelector('#density-space-pill').textContent.trim() === 'ARRI LogC3'")
            log_hint = cdp.js("document.querySelector('#density-space-hint').textContent.trim()")
            self.check("输出空间切换 ARRI LogC3 并提示中间片/发灰处理",
                       "LogC3" in log_hint and "中间片" in log_hint, log_hint[:80])
            cdp.js("""(() => {
              const el = document.querySelector('#density-output-space');
              el.value = 'sRGB';
              el.dispatchEvent(new Event('change', {bubbles: true}));
            })()""")
            self.wait_state(lambda s: current_corr(s).get("DensityCorrection", {}).get("OutputSpace") == "sRGB"
                            and s.get("density", {}).get("output_space") == "sRGB")

            # 同卷保存 / 套用 / 删除
            rolls_before = {r["id"] for r in (self.get_state().get("density_rolls") or [])}
            cdp.js("""(() => {
              const el = document.querySelector('#density-roll-name');
              el.value = 'UI 自动验收卷';
              el.dispatchEvent(new Event('input', {bubbles: true}));
              document.querySelector('#density-roll-save').click();
            })()""")
            st_roll = self.wait_state(lambda s: any(
                r.get("name") == "UI 自动验收卷" and r.get("id") not in rolls_before
                for r in s.get("density_rolls", [])))
            rid = next(r["id"] for r in st_roll["density_rolls"]
                       if r.get("name") == "UI 自动验收卷" and r["id"] not in rolls_before)
            cdp.js(f"""(() => {{
              const el = document.querySelector('#d-master-shift');
              el.value = '0.12';
              el.dispatchEvent(new Event('input', {{bubbles: true}}));
            }})()""")
            self.wait_state(lambda s: abs(float(current_corr(s).get("DensityCorrection", {}).get("MasterShift", 0)) - 0.12) < 0.001)
            cdp.js(f"""(() => {{
              const sel = document.querySelector('#density-roll-select');
              sel.value = {json.dumps(rid)};
              sel.dispatchEvent(new Event('change', {{bubbles: true}}));
              document.querySelector('#density-roll-apply').click();
            }})()""")
            st_applied = self.wait_state(lambda s: abs(float(current_corr(s).get("DensityCorrection", {}).get("MasterShift", 0)) - 0.05) < 0.001)
            self.check("同卷设置保存后套用恢复 MasterShift=0.05",
                       len(st_roll["density_rolls"]) >= 1, f"id={rid}")
            cdp.js(f"""(() => {{
              const sel = document.querySelector('#density-roll-select');
              sel.value = {json.dumps(rid)};
              sel.dispatchEvent(new Event('change', {{bubbles: true}}));
              document.querySelector('#density-roll-delete').click();
            }})()""")
            self.wait_state(lambda s: not any(r.get("id") == rid for r in s.get("density_rolls", [])))
            self.check("同卷设置删除成功", True, "")

            # 完整原理与依据帮助对话框
            cdp.js("document.querySelector('#density-help-btn').click()")
            self.wait_js(cdp, "!document.querySelector('#modal-density-help').classList.contains('hidden')")
            help_ui = cdp.js("""(() => {
              const m = document.querySelector('#modal-density-help');
              const t = m.innerText.replace(/\\s+/g, ' ');
              return {
                len: t.length,
                cineon: t.includes('Cineon'), black: t.includes('95'), grey: t.includes('470'), white: t.includes('685'),
                namicolor: t.includes('NamiColor'), note: t.includes('很多朋友对去色罩还是很头疼'),
                comment: t.includes('评论区') || t.includes('评论'), nlp: t.includes('NLP'),
                log: t.includes('LogC3') || t.includes('Cineon'), clean: t.includes('洁净室'),
                graypoint: t.includes('灰点吸管') && t.includes('Photoshop') && t.includes('Rec.709'),
                adobe: t.includes('helpx.adobe.com'),
              };
            })()""")
            self.check("内置《去色罩原理与依据》覆盖理论、评论方法、灰点吸管与来源",
                       help_ui["len"] > 4500 and all(help_ui[k] for k in ("cineon", "black", "grey", "white", "namicolor", "note", "nlp", "clean", "graypoint", "adobe")),
                       f"len={help_ui['len']} · {help_ui}")
            time.sleep(0.4)
            self.shot(cdp, "14_density_help.png")
            cdp.js("document.querySelector('#modal-density-help [data-close]').click()")
            self.wait_js(cdp, "document.querySelector('#modal-density-help').classList.contains('hidden')")

            # 回到正片设置，继续经典 UI 检查
            cdp.js("document.querySelector('#btn-reset').click()")
            st_back = self.wait_state(lambda s: s["active_preset"] == "positive" and not s.get("density", {}).get("enabled"))
            self.check("重置后密度引擎关闭且回到原 14-bit 正片管线", not st_back["density"]["enabled"], st_back["active_preset"])

            # 5b) 经典桌面 UI：菜单栏 / 五个工具窗 / 缩放 / 裁切虚线 / 8-bit 数值框 / 模式
            cdp.js("document.querySelectorAll('.toast').forEach(t => t.remove())")
            cdp.js("document.querySelector('.menu-btn[data-menu=\"file\"]').click()")
            self.wait_js(cdp, "!document.querySelector('.menu-drop[data-menu-panel=\"file\"]').classList.contains('hidden')")
            menu_ui = cdp.js("""(() => ({
              visible: !document.querySelector('.menu-drop[data-menu-panel="file"]').classList.contains('hidden'),
              items: document.querySelectorAll('.menu-drop[data-menu-panel="file"] .menu-item').length,
              enabled: [...document.querySelectorAll('.menu-drop[data-menu-panel="file"] .menu-item[data-need-file]')].every(b => !b.disabled),
            }))()""")
            self.check("经典菜单栏可展开且文件命令可用",
                       menu_ui["visible"] and menu_ui["items"] >= 4 and menu_ui["enabled"], str(menu_ui))
            cdp.js("document.body.click()")
            self.wait_js(cdp, "document.querySelector('.menu-drop[data-menu-panel=\"file\"]').classList.contains('hidden')")

            cdp.js("document.querySelector('.tabs .tab[data-tab=\"curves\"]').click()")
            self.wait_js(cdp, "document.querySelector('[data-panel=\"curves\"]').offsetHeight > 0")
            self.wait_js(cdp, "document.querySelector('#curve-canvas').width > 100")
            time.sleep(0.35)
            self.shot(cdp, "06_curves.png")
            tab_ui = cdp.js("""(() => ({
              channels: document.querySelectorAll('#curve-channels button').length,
              linked: document.querySelector('.corr-btn[data-goto-tab="curves"]').classList.contains('active'),
            }))()""")
            self.check("曲线工具窗与左栏快捷按钮联动", tab_ui["channels"] == 4 and tab_ui["linked"], str(tab_ui))
            tabs_ok = {}
            for t, shot in [('color', '07_color.png'), ('detail', '08_detail.png'),
                            ('fx', '08b_fx_ai.png'), ('output', '09_output.png')]:
                cdp.js(f"document.querySelector('.tabs .tab[data-tab=\"{t}\"]').click()")
                self.wait_js(cdp, f"document.querySelector('[data-panel=\"{t}\"]').offsetHeight > 0")
                tabs_ok[t] = cdp.js(f"document.querySelector('[data-panel=\"{t}\"]').offsetHeight > 0")
                time.sleep(0.25)
                self.shot(cdp, shot)

            # AI 强力除尘面板：结构完整、控件默认值与安装状态一致（不联网、不触发下载）
            cdp.js("document.querySelector('.tabs .tab[data-tab=\"fx\"]').click()")
            self.wait_js(cdp, "document.querySelector('[data-panel=\"fx\"]').offsetHeight > 0")
            cdp.js("document.querySelector('#grp-ai-dust').scrollIntoView({block:'center'})")
            time.sleep(0.25)
            self.shot(cdp, "08b_fx_ai.png")
            ai_ui = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              const grp = q('#grp-ai-dust');
              const vis = el => !!(el && !el.hidden && el.offsetWidth > 0 && el.offsetHeight > 0);
              return {
                exists: !!grp,
                panelVisible: vis(grp),
                state: (q('#ai-dust-state') || {}).textContent?.trim() || '',
                version: (q('#ai-dust-version') || {}).textContent?.trim() || '',
                updateStatus: (q('#ai-dust-update') || {}).textContent?.trim() || '',
                engine: (q('#ai-dust-engine') || {}).textContent?.trim() || '',
                installBtn: vis(q('#btn-ai-install')),
                reinstallBtn: vis(q('#btn-ai-reinstall')),
                updateBtn: vis(q('#btn-ai-update')),
                checkBtn: vis(q('#btn-ai-check')),
                hintVisible: vis(q('#ai-dust-install-hint')),
                detectDisabled: !!(q('#btn-ai-detect') || {}).disabled,
                clearDisabled: !!(q('#btn-ai-clear') || {}).disabled,
                enableDisabled: !!(q('#ai-dust-enabled') || {}).disabled,
                summary: (q('#ai-dust-summary') || {}).textContent?.trim() || '',
                detail: (q('#ai-dust-detail') || {}).textContent?.trim() || '',
                cats: [...document.querySelectorAll('.ai-cat')].map(x => x.checked),
                catCount: document.querySelectorAll('.ai-cat').length,
                sens: (q('#ai-dust-sens') || {}).value || '',
                sensLabel: (q('#ai-dust-sens-val') || {}).textContent?.trim() || '',
                autoMode: !!(q('#ai-dust-mode-seg button[data-ai-mode="auto"]') || {}).classList?.contains('active'),
                progressHidden: !!(q('#ai-dust-progress-wrap') || {}).hidden,
                license: (q('#ai-dust-license-note') || {}).textContent?.trim() || '',
                overflowX: grp ? grp.scrollWidth - grp.clientWidth : -1,
              };
            })()""")
            installed_ui = ai_ui["state"] == "已安装"
            if installed_ui:
                ai_state_ok = (ai_ui["reinstallBtn"] and ai_ui["checkBtn"]
                               and not ai_ui["installBtn"] and not ai_ui["hintVisible"]
                               and "·" in ai_ui["engine"]
                               and ai_ui["version"] not in ("", "—")
                               and ai_ui["updateStatus"] != "")
            else:
                ai_state_ok = ("未安装" in ai_ui["state"] and ai_ui["installBtn"]
                               and not ai_ui["reinstallBtn"] and not ai_ui["checkBtn"]
                               and not ai_ui["updateBtn"] and ai_ui["hintVisible"]
                               and ai_ui["version"] == "—"
                               and ai_ui["updateStatus"] == "安装后自动检查"
                               and ai_ui["engine"] == "—")
            ai_detect_ok = (not ai_ui["detectDisabled"]) if installed_ui else ai_ui["detectDisabled"]
            ai_ok = (ai_ui["exists"] and ai_ui["panelVisible"] and ai_state_ok
                     and ai_detect_ok and ai_ui["clearDisabled"] and ai_ui["enableDisabled"]
                     and ai_ui["summary"] == "未运行" and ai_ui["detail"] == "—"
                     and ai_ui["catCount"] == 4 and ai_ui["cats"] == [True, True, True, True]
                     and ai_ui["sens"] == "100" and ai_ui["sensLabel"] == "100%"
                     and ai_ui["autoMode"] and ai_ui["progressHidden"]
                     and "GPL-3.0" in ai_ui["license"] and ai_ui["overflowX"] <= 1)
            self.check("AI 强力除尘面板：结构 / 默认值 / 组件状态与许可声明一致", ai_ok, str(ai_ui))

            cdp.js("document.querySelector('.corr-btn[data-goto-tab=\"tone\"]').click()")
            self.wait_js(cdp, "document.querySelector('[data-panel=\"tone\"]').offsetHeight > 0")
            tabs_ok["tone"] = cdp.js("document.querySelector('[data-panel=\"tone\"]').offsetHeight > 0")
            self.check("工具窗标签均可切换（含特效 / AI 除尘）", all(tabs_ok.values()), str(tabs_ok))

            cdp.js("document.querySelector('#zoom-seg button[data-zoom=\"actual\"]').click()")
            z1 = cdp.js("document.querySelector('#zoom-value').textContent.trim()")
            cdp.js("document.querySelector('#btn-zoom-in').click()")
            z2 = cdp.js("document.querySelector('#zoom-value').textContent.trim()")
            cdp.js("document.querySelector('#zoom-seg button[data-zoom=\"fit\"]').click()")
            z3 = cdp.js("document.querySelector('#zoom-value').textContent.trim()")
            zs3 = cdp.js("document.querySelector('#status-zoom').textContent.trim()")
            self.check("查看缩放：实际像素 / 放大 / 适应窗口",
                       "100%" in z1 and "120%" in z2 and "适应" in zs3 and "%" in z3, f"{z1} -> {z2} -> {z3} / {zs3}")

            # 缩小体验：连续点击缩小不硬跳；可平滑缩到低于适应比例，滑块可任意缩放
            cdp.js("document.querySelector('#zoom-seg button[data-zoom=\"fit\"]').click()")
            time.sleep(0.12)
            fit_now = cdp.js("parseFloat(document.querySelector('#zoom-value').textContent)")
            cdp.js("document.querySelector('#zoom-seg button[data-zoom=\"actual\"]').click()")
            cdp.js("document.querySelector('#btn-zoom-in').click()")
            time.sleep(0.1)
            shrink_pcts = []
            for _ in range(4):
                cdp.js("document.querySelector('#btn-zoom-out').click()")
                time.sleep(0.08)
                shrink_pcts.append(cdp.js("parseFloat(document.querySelector('#zoom-value').textContent)"))
            shrink_ui = cdp.js("""(() => ({
              pct: parseFloat(document.querySelector('#zoom-value').textContent),
              status: document.querySelector('#status-zoom').textContent.trim(),
              fitActive: document.querySelector('#zoom-seg button[data-zoom="fit"]').classList.contains('active'),
              slider: document.querySelector('#zoom-slider').value,
              centered: (() => { const im=document.querySelector('#img-developed').getBoundingClientRect();
                const sc=document.querySelector('#viewport-scroll').getBoundingClientRect();
                return Math.abs((im.left+im.width/2)-(sc.left+sc.width/2)) < 4 && Math.abs((im.top+im.height/2)-(sc.top+sc.height/2)) < 4; })(),
            }))()""")
            cdp.js("(()=>{const s=document.querySelector('#zoom-slider'); s.value='150'; s.dispatchEvent(new Event('input',{bubbles:true}));})()")
            time.sleep(0.12)
            slider_pct = cdp.js("parseFloat(document.querySelector('#zoom-value').textContent)")
            self.check("缩小体验：连续平滑缩小（不硬跳），可缩到低于适应比例并保持居中，缩放滑块可调 150%",
                       shrink_pcts[0] < 120 and shrink_pcts[1] < shrink_pcts[0] and shrink_pcts[2] < shrink_pcts[1]
                       and shrink_ui["pct"] < fit_now and not shrink_ui["fitActive"] and "适应" not in shrink_ui["status"]
                       and shrink_ui["centered"] and abs(int(shrink_ui["slider"]) - round(shrink_ui["pct"])) <= 1
                       and abs(slider_pct - 150) <= 1,
                       f"fit={fit_now}% steps={shrink_pcts} ui={shrink_ui} slider={slider_pct}")

            # 直接框选放大：在画面上拖出选框，松开后放大到选框并居中
            cdp.js("document.querySelector('#zoom-seg button[data-zoom=\"fit\"]').click()")
            time.sleep(0.15)
            fit_pct = cdp.js("parseFloat(document.querySelector('#zoom-value').textContent)")
            box_r = cdp.js("""(() => { const r = document.querySelector('#img-developed').getBoundingClientRect();
              return {x: r.left, y: r.top, w: r.width, h: r.height}; })()""")
            bx0 = box_r["x"] + box_r["w"] * 0.30
            by0 = box_r["y"] + box_r["h"] * 0.35
            bx1 = box_r["x"] + box_r["w"] * 0.55
            by1 = box_r["y"] + box_r["h"] * 0.60
            mouse_ev("mouseMoved", bx0, by0, 0)
            mouse_ev("mousePressed", bx0, by0, 1)
            time.sleep(0.05)
            mouse_ev("mouseMoved", (bx0 + bx1) / 2, (by0 + by1) / 2, 1)
            mouse_ev("mouseMoved", bx1, by1, 1)
            time.sleep(0.12)
            mq_ui = cdp.js("""(() => {
              const m = document.querySelector('#zoom-marquee');
              const l = document.querySelector('#zoom-marquee-label');
              return {hidden: m.hidden, w: m.offsetWidth, h: m.offsetHeight, label: l.textContent.trim()};
            })()""")
            self.shot(cdp, "23_zoom_marquee.png")
            mouse_ev("mouseReleased", bx1, by1, 0)
            time.sleep(0.25)
            zbox = cdp.js("""(() => {
              const img = document.querySelector('#img-developed').getBoundingClientRect();
              const scEl = document.querySelector('#viewport-scroll');
              const sc = scEl.getBoundingClientRect();
              const cx = img.left + img.width * 0.425;
              const cy = img.top + img.height * 0.475;
              return {
                pct: parseFloat(document.querySelector('#zoom-value').textContent),
                marqueeHidden: document.querySelector('#zoom-marquee').hidden,
                actualActive: document.querySelector('#zoom-seg button[data-zoom="actual"]').classList.contains('active'),
                dx: Math.abs(cx - (sc.left + sc.width / 2)),
                dy: Math.abs(cy - (sc.top + sc.height / 2)),
                scrollLeft: scEl.scrollLeft, scrollTop: scEl.scrollTop,
              };
            })()""")
            self.check("画布框选放大：拖动显示选区与目标倍率，松开后放大并居中到框选区域",
                       not mq_ui["hidden"] and mq_ui["w"] > 20 and mq_ui["h"] > 20
                       and mq_ui["label"].endswith("%")
                       and zbox["pct"] > fit_pct + 20 and zbox["marqueeHidden"]
                       and zbox["actualActive"] and zbox["dx"] < 40 and zbox["dy"] < 40
                       and (zbox["scrollLeft"] > 0 or zbox["scrollTop"] > 0),
                       f"fit={fit_pct}% marquee={mq_ui} box={zbox}")
            self.shot(cdp, "24_zoom_box_result.png")

            # 放大后画布可平移：左键直接拖动平移（无需空格），光标为抓取手形
            direct_before = cdp.js("""(() => {
              const s = document.querySelector('#viewport-scroll');
              const w = document.querySelector('#canvas-wrap');
              return {l: s.scrollLeft, t: s.scrollTop,
                canPan: document.body.classList.contains('canvas-pannable'),
                cursor: getComputedStyle(w).cursor}; })()""")
            vp_r = cdp.js("""(() => { const r = document.querySelector('#viewport-scroll').getBoundingClientRect();
              return {x: r.left, y: r.top, w: r.width, h: r.height}; })()""")
            dcx = vp_r["x"] + vp_r["w"] * 0.55
            dcy = vp_r["y"] + vp_r["h"] * 0.58
            mouse_ev("mouseMoved", dcx, dcy, 0)
            mouse_ev("mousePressed", dcx, dcy, 1)
            time.sleep(0.05)
            mouse_ev("mouseMoved", dcx - 80, dcy - 50, 1)
            time.sleep(0.1)
            direct_panning = cdp.js("document.body.classList.contains('canvas-panning')")
            mouse_ev("mouseReleased", dcx - 80, dcy - 50, 0)
            time.sleep(0.12)
            direct_after = cdp.js("""(() => {
              const s = document.querySelector('#viewport-scroll');
              const w = document.querySelector('#canvas-wrap');
              return {l: s.scrollLeft, t: s.scrollTop,
                canPan: document.body.classList.contains('canvas-pannable'),
                panning: document.body.classList.contains('canvas-panning'),
                cursor: getComputedStyle(w).cursor}; })()""")
            self.check("放大后左键直接拖动平移：无需空格，画面随手势移动，松开恢复抓手光标",
                       direct_before["canPan"] and direct_before["cursor"] == "grab"
                       and direct_panning and not direct_after["panning"] and direct_after["canPan"]
                       and direct_after["cursor"] == "grab"
                       and abs((direct_after["l"] - direct_before["l"]) - 80) <= 4
                       and abs((direct_after["t"] - direct_before["t"]) - 50) <= 4,
                       f"before={direct_before} after={direct_after} panning={direct_panning}")

            # 空格 + 拖动平移放大后的画面
            pan_before = cdp.js("""(() => { const s = document.querySelector('#viewport-scroll');
              return {l: s.scrollLeft, t: s.scrollTop}; })()""")
            cdp.call("Input.dispatchKeyEvent", {
                "type": "rawKeyDown", "key": " ", "code": "Space",
                "windowsVirtualKeyCode": 32, "nativeVirtualKeyCode": 32,
            })
            time.sleep(0.08)
            pan_ready = cdp.js("document.body.classList.contains('pan-ready')")
            pcx = box_r["x"] + box_r["w"] * 0.5
            pcy = box_r["y"] + box_r["h"] * 0.5
            mouse_ev("mouseMoved", pcx, pcy, 0)
            mouse_ev("mousePressed", pcx, pcy, 1)
            time.sleep(0.05)
            mouse_ev("mouseMoved", pcx - 70, pcy - 45, 1)
            time.sleep(0.1)
            panning_cls = cdp.js("document.body.classList.contains('canvas-panning')")
            mouse_ev("mouseReleased", pcx - 70, pcy - 45, 0)
            cdp.call("Input.dispatchKeyEvent", {
                "type": "keyUp", "key": " ", "code": "Space",
                "windowsVirtualKeyCode": 32, "nativeVirtualKeyCode": 32,
            })
            time.sleep(0.12)
            pan_after = cdp.js("""(() => { const s = document.querySelector('#viewport-scroll');
              return {l: s.scrollLeft, t: s.scrollTop,
                ready: document.body.classList.contains('pan-ready'),
                panning: document.body.classList.contains('canvas-panning')}; })()""")
            self.check("空格 + 拖动平移：放大后的画面随手势滚动，松开恢复抓手光标",
                       pan_ready and panning_cls and not pan_after["ready"] and not pan_after["panning"]
                       and abs((pan_after["l"] - pan_before["l"]) - 70) <= 4
                       and abs((pan_after["t"] - pan_before["t"]) - 45) <= 4,
                       f"before={pan_before} after={pan_after} ready={pan_ready} panning={panning_cls}")

            # 放大后 Shift + 拖动仍可框选放大，不触发平移
            shift_before = cdp.js("""(() => {
              const s = document.querySelector('#viewport-scroll');
              const r = s.getBoundingClientRect();
              return {l: s.scrollLeft, t: s.scrollTop,
                pct: parseFloat(document.querySelector('#zoom-value').textContent),
                x: r.left, y: r.top, w: r.width, h: r.height}; })()""")
            sbx0 = shift_before["x"] + shift_before["w"] * 0.32
            sby0 = shift_before["y"] + shift_before["h"] * 0.38
            sbx1 = shift_before["x"] + shift_before["w"] * 0.62
            sby1 = shift_before["y"] + shift_before["h"] * 0.66
            mouse_ev("mouseMoved", sbx0, sby0, 0, 8)
            mouse_ev("mousePressed", sbx0, sby0, 1, 8)
            time.sleep(0.05)
            mouse_ev("mouseMoved", sbx1, sby1, 1, 8)
            time.sleep(0.1)
            shift_mq_visible = cdp.js("!document.querySelector('#zoom-marquee').hidden && document.body.classList.contains('zoom-dragging')")
            mouse_ev("mouseReleased", sbx1, sby1, 0, 8)
            time.sleep(0.25)
            shift_after = cdp.js("""(() => ({
              pct: parseFloat(document.querySelector('#zoom-value').textContent),
              marqueeHidden: document.querySelector('#zoom-marquee').hidden,
              dragging: document.body.classList.contains('zoom-dragging'),
              canPan: document.body.classList.contains('canvas-pannable'),
              cursor: getComputedStyle(document.querySelector('#canvas-wrap')).cursor,
            }))()""")
            self.check("放大后 Shift + 拖动框选放大：显示选框并进一步放大，松开恢复抓手光标",
                       shift_mq_visible and not shift_after["dragging"] and shift_after["marqueeHidden"]
                       and shift_after["pct"] > shift_before["pct"] + 5
                       and shift_after["canPan"] and shift_after["cursor"] == "grab",
                       f"before={shift_before['pct']}% after={shift_after} mq={shift_mq_visible}")

            # 滚轮以指针为锚点缩放；缩回适应窗口
            cdp.js("document.querySelector('#zoom-seg button[data-zoom=\"fit\"]').click()")
            time.sleep(0.15)
            fit_pct2 = cdp.js("parseFloat(document.querySelector('#zoom-value').textContent)")
            wheel_r = cdp.js("""(() => { const r = document.querySelector('#img-developed').getBoundingClientRect();
              return {x: r.left, y: r.top, w: r.width, h: r.height}; })()""")
            wx = wheel_r["x"] + wheel_r["w"] * 0.35
            wy = wheel_r["y"] + wheel_r["h"] * 0.40
            cdp.call("Input.dispatchMouseEvent", {
                "type": "mouseWheel", "x": wx, "y": wy, "deltaX": 0, "deltaY": -240,
            })
            time.sleep(0.25)
            zwheel = cdp.js("""(() => {
              const img = document.querySelector('#img-developed').getBoundingClientRect();
              return {
                pct: parseFloat(document.querySelector('#zoom-value').textContent),
                px: img.left + img.width * 0.35, py: img.top + img.height * 0.40,
              };
            })()""")
            cdp.call("Input.dispatchMouseEvent", {
                "type": "mouseWheel", "x": wx, "y": wy, "deltaX": 0, "deltaY": 240,
            })
            time.sleep(0.2)
            zwheel_back = cdp.js("""(() => ({
              fitActive: document.querySelector('#zoom-seg button[data-zoom="fit"]').classList.contains('active'),
              status: document.querySelector('#status-zoom').textContent.trim(),
            }))()""")
            self.check("滚轮缩放：以鼠标位置为锚点放大，反向滚轮回到适应窗口",
                       zwheel["pct"] > fit_pct2 * 1.2
                       and abs(zwheel["px"] - wx) <= 20 and abs(zwheel["py"] - wy) <= 20
                       and zwheel_back["fitActive"] and "适应" in zwheel_back["status"],
                       f"fit={fit_pct2}% wheel={zwheel} cursor=({wx:.1f},{wy:.1f}) back={zwheel_back}")

            # 双击切换适应 / 100%
            def dbl_click_at(x, y):
                for cc in (1, 2):
                    cdp.call("Input.dispatchMouseEvent", {
                        "type": "mousePressed", "x": x, "y": y, "button": "left",
                        "buttons": 1, "clickCount": cc,
                    })
                    cdp.call("Input.dispatchMouseEvent", {
                        "type": "mouseReleased", "x": x, "y": y, "button": "left",
                        "buttons": 0, "clickCount": cc,
                    })
            dbl_r = cdp.js("""(() => { const r = document.querySelector('#img-developed').getBoundingClientRect();
              return {x: r.left + r.width * 0.5, y: r.top + r.height * 0.5}; })()""")
            dbl_click_at(dbl_r["x"], dbl_r["y"])
            time.sleep(0.2)
            dbl_ui = cdp.js("""(() => ({
              pct: parseFloat(document.querySelector('#zoom-value').textContent),
              fitActive: document.querySelector('#zoom-seg button[data-zoom="fit"]').classList.contains('active'),
            }))()""")
            dbl_r2 = cdp.js("""(() => { const r = document.querySelector('#img-developed').getBoundingClientRect();
              return {x: r.left + r.width * 0.5, y: r.top + r.height * 0.5}; })()""")
            dbl_click_at(dbl_r2["x"], dbl_r2["y"])
            time.sleep(0.2)
            dbl_back = cdp.js("""(() => ({
              fitActive: document.querySelector('#zoom-seg button[data-zoom="fit"]').classList.contains('active'),
              status: document.querySelector('#status-zoom').textContent.trim(),
            }))()""")
            self.check("双击画布：适应窗口 → 100% → 适应窗口",
                       abs(dbl_ui["pct"] - 100) < 1 and not dbl_ui["fitActive"]
                       and dbl_back["fitActive"] and "适应" in dbl_back["status"],
                       f"first={dbl_ui} back={dbl_back}")

            cdp.js("document.querySelector('#btn-grid').click()")
            g1 = cdp.js("document.querySelector('#canvas-wrap').classList.contains('crop-off')")
            cdp.js("document.querySelector('#btn-grid').click()")
            g2 = cdp.js("document.querySelector('#canvas-wrap').classList.contains('crop-off')")
            self.check("裁切虚线可显示 / 隐藏", bool(g1) and not g2, f"off={g1} -> off={g2}")

            lv_ui = cdp.js("""(() => {
              const q = (ch, lv) => document.querySelector(`.lv-input[data-ch="${ch}"][data-level="${lv}"]`);
              return {
                n: document.querySelectorAll('.lv-input').length,
                hs: q(0, 'highlight').value, sh: q(0, 'shadow').value, gr: q(0, 'gray').value,
              };
            })()""")
            self.check("四通道 8-bit 数值框与 14-bit 设置同步",
                       lv_ui["n"] == 12 and lv_ui["hs"] == "225" and lv_ui["sh"] == "15" and lv_ui["gr"] == "128",
                       str(lv_ui))
            cdp.js("""(() => {
              const el = document.querySelector('.lv-input[data-ch="0"][data-level="highlight"]');
              el.value = '200';
              el.dispatchEvent(new Event('change', {bubbles: true}));
            })()""")
            st_lv = self.wait_state(lambda s: int(current_corr(s)["Highlight"][0]) == 12800)
            self.check("8-bit 高光 200 写回 14-bit=12800",
                       int(current_corr(st_lv)["Highlight"][0]) == 12800, str(current_corr(st_lv)["Highlight"]))
            cdp.js("document.querySelector('#corr-reset').click()")
            st_rst = self.wait_state(lambda s: int(current_corr(s)["Highlight"][0]) == 14400 and s["active_preset"] == "positive")
            self.check("左栏重置按钮恢复原设置", st_rst["active_preset"] == "positive", st_rst["active_preset"])

            cdp.js("""(() => {
              const el = document.querySelector('#mode-select');
              el.value = '3';
              el.dispatchEvent(new Event('change', {bubbles: true}));
            })()""")
            st_mode = self.wait_state(lambda s: int(current_corr(s).get("Mode", 0)) == 3)
            self.check("模式下拉写入 Mode=3（线稿黑白）", int(current_corr(st_mode).get("Mode", 0)) == 3,
                       str(current_corr(st_mode).get("Mode")))
            cdp.js("""(() => {
              const el = document.querySelector('#mode-select');
              el.value = '0';
              el.dispatchEvent(new Event('change', {bubbles: true}));
            })()""")
            self.wait_state(lambda s: int(current_corr(s).get("Mode", 0)) == 0)
            cdp.js("document.querySelector('#corr-reset').click()")
            self.wait_state(lambda s: s["active_preset"] == "positive" and int(current_corr(s)["Mode"]) == 0)

            cdp.js("document.querySelector('.menu-btn[data-menu=\"maint\"]').click()")
            self.wait_js(cdp, "!document.querySelector('.menu-drop[data-menu-panel=\"maint\"]').classList.contains('hidden')")
            cdp.js("document.querySelector('.menu-item[data-cmd=\"fw-scan\"]').click()")
            self.wait_js(cdp, "[...document.querySelectorAll('.toast')].some(t => t.textContent.includes('848 固件校验通过') || t.textContent.includes('848 固件校验未通过'))", timeout=15)
            fw_toast = cdp.js("[...document.querySelectorAll('.toast')].map(t => t.textContent).join(' | ')")
            if "848 固件校验通过" in fw_toast:
                self.check("维护保养菜单：校验 848 固件目录", True, fw_toast[:120])
            else:
                # 公开仓库不附带原厂固件：无固件目录时应如实提示“未通过 / 未找到”
                self.check("维护保养菜单：无固件目录时如实提示未通过", "848 固件校验未通过" in fw_toast and ("未找到" in fw_toast), fw_toast[:120])

            # 6) 打开“模拟扫描”对话框并截图
            cdp.js("document.querySelectorAll('.toast').forEach(t => t.remove())")
            cdp.js("document.querySelector('#btn-scan').click()")
            self.wait_js(cdp, "!document.querySelector('#modal-scan').classList.contains('hidden')")
            self.wait_js(cdp, "document.querySelectorAll('#scan-frame option').length >= 4")
            self.wait_js(cdp, "document.querySelector('#scan-fw-note').textContent.includes('848')", timeout=15)
            scan_ui = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              return {
                frames: q('#scan-frame').options.length,
                frame: q('#scan-frame').options[q('#scan-frame').selectedIndex].textContent.trim(),
                dpi: [...document.querySelectorAll('#scan-dpi-seg button')].map(b => ({v: b.dataset.dpi, on: b.classList.contains('active')})),
                scene: [...document.querySelectorAll('#scan-scene-seg button')].map(b => ({v: b.dataset.scene, on: b.classList.contains('active')})),
                estimate: q('#scan-estimate').textContent.trim(),
                fw: q('#scan-fw-note').textContent.trim(),
              };
            })()""")
            self.check("扫描对话框列出画幅", scan_ui["frames"] >= 4, f"{scan_ui['frames']} 个 · 当前 {scan_ui['frame']}")
            self.check("扫描对话框识别 848 固件", "848" in scan_ui["fw"], scan_ui["fw"][:80])
            cdp.js("document.querySelectorAll('.toast').forEach(t => t.remove())")
            time.sleep(0.5)
            self.shot(cdp, "03_scan_modal.png")

            # 7) 在扫描对话框中选择 6×6 / 320 dpi / 内建色卡，然后开始扫描
            cdp.js("""(() => {
              const sel = document.querySelector('#scan-frame');
              const opt = [...sel.options].find(o => o.textContent.includes('6×6')) || sel.options[0];
              sel.value = opt.value;
              sel.dispatchEvent(new Event('change', {bubbles: true}));
              const dpi = [...document.querySelectorAll('#scan-dpi-seg button')].find(b => b.dataset.dpi === '950');
              if (dpi) dpi.click();
              const sc = [...document.querySelectorAll('#scan-scene-seg button')].find(b => b.dataset.scene === 'chart');
              if (sc) sc.click();
            })()""")
            time.sleep(0.2)
            cdp.js("document.querySelector('#scan-start').click()")
            self.wait_js(cdp, "document.querySelector('#scan-start').textContent.includes('再次扫描')", timeout=120)
            # 日志逐行动画播放：等它播完（每行约 160ms，9~10 行）
            self.wait_js(cdp, "document.querySelectorAll('#scan-log .log-line').length >= 8", timeout=15)
            time.sleep(2.2)
            scan_done = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              const lines = [...document.querySelectorAll('#scan-log .log-line')];
              return {
                name: q('#stage-file-name').textContent.trim(),
                dims: q('#fact-dims').textContent.trim(),
                frame: q('#fact-frame').textContent.trim(),
                take: q('#fact-take').textContent.trim(),
                logCount: lines.length,
                logOk: lines.filter(l => /ok|完成|通过/.test(l.textContent) || l.classList.contains('ok')).length,
                logText: lines.map(l => l.textContent.replace(/\\s+/g, ' ').trim()).join(' | ').slice(0, 400),
                terminalVisible: q('#scan-terminal').offsetHeight > 0,
                modalOpen: !q('#modal-scan').classList.contains('hidden'),
              };
            })()""")
            self.check("模拟扫描生成新 3F 并自动打开", scan_done["name"] != "demo_848.fff" and scan_done["name"].lower().endswith(".fff"),
                       f"{scan_done['name']} · {scan_done['dims']} · {scan_done['frame']}")
            self.check("扫描结果画幅为 6×6 且记录 take", "6×6" in scan_done["frame"] and scan_done["take"].startswith("take"),
                       f"{scan_done['frame']} / {scan_done['take']}")
            self.check("扫描日志完整播放", scan_done["logCount"] >= 8 and scan_done["modalOpen"], f"{scan_done['logCount']} 行")
            self.shot(cdp, "04_scan_result.png")

            # 8) 关闭扫描对话框 → 现代工作流：胶片图库切换 / 批量自动校正 / 批量导出 / 确认框
            cdp.js("document.querySelector('#scan-cancel').click()")
            self.wait_js(cdp, "document.querySelector('#modal-scan').classList.contains('hidden')")
            time.sleep(0.4)
            lib_ui = cdp.js("""(() => {
              const items = [...document.querySelectorAll('#filmstrip-track .fs-item')].map(el => ({
                id: el.dataset.id,
                name: el.querySelector('.fs-name')?.textContent.trim() || '',
                active: el.classList.contains('active'),
              }));
              return {
                count: document.querySelector('#fs-count').textContent.trim(),
                items,
                activeName: document.querySelector('#cb-file-name').textContent.trim(),
              };
            })()""")
            self.check("模拟扫描结果自动加入胶片图库（2 张）",
                       lib_ui["count"] == "2 张" and len(lib_ui["items"]) == 2
                       and any(it["name"] == "demo_848.fff" for it in lib_ui["items"])
                       and any(it["active"] and it["name"].endswith(".fff") and it["name"] != "demo_848.fff"
                               for it in lib_ui["items"]),
                       lib_ui)
            first_id = next(it["id"] for it in lib_ui["items"] if it["name"] == "demo_848.fff")
            cdp.js("document.querySelector('#filmstrip-track .fs-item').click()")
            self.wait_state(lambda s: s.get("active_id") == first_id, timeout=30)
            self.wait_js(cdp, "document.querySelector('#cb-file-name').textContent.trim() === 'demo_848.fff'")
            self.check("点击胶片图库缩略图切换当前照片", True, "demo_848.fff (+ 图库 1/2)")
            time.sleep(0.4)
            self.shot(cdp, "16_library.png")

            # 7b) 前后对比：原片 / 分屏 / 成片三态 + 按住 \ 临时查看原片
            compare0 = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              q('.compare-btn[data-compare="original"]').click();
              return {
                cls: q('#canvas-wrap').className,
                origDisplay: getComputedStyle(q('#img-original')).display,
                origClip: getComputedStyle(q('#img-original')).clipPath,
                active: q('.compare-btn.active')?.dataset.compare || '',
                beforeLabel: q('#btn-before span')?.textContent.trim() || '',
              };
            })()""")
            self.wait_js(cdp, "document.querySelector('#img-original').naturalWidth > 0")
            self.check("前后对比：切换原片为全幅未调整预览",
                       "compare-original" in compare0["cls"] and compare0["origDisplay"] != "none"
                       and compare0["origClip"] in ("none", "") and compare0["active"] == "original"
                       and compare0["beforeLabel"] == "查看成片", compare0)
            self.shot(cdp, "17_compare_original.png")
            cdp.js("document.querySelector('.compare-btn[data-compare=\"developed\"]').click()")
            hold_on = cdp.js("""(() => {
              document.dispatchEvent(new KeyboardEvent('keydown', {code:'Backslash', bubbles:true}));
              return document.querySelector('#canvas-wrap').classList.contains('compare-original');
            })()""")
            hold_off = cdp.js("""(() => {
              document.dispatchEvent(new KeyboardEvent('keyup', {code:'Backslash', bubbles:true}));
              const c = document.querySelector('#canvas-wrap');
              return {orig: c.classList.contains('compare-original'),
                      active: document.querySelector('.compare-btn.active')?.dataset.compare || ''};
            })()""")
            self.check("按住 \\ 临时查看原片，松开恢复原对比模式",
                       bool(hold_on) and not hold_off["orig"] and hold_off["active"] == "developed", hold_off)
            split_ui = cdp.js("""(() => {
              document.querySelector('.compare-btn[data-compare="split"]').click();
              const c = document.querySelector('#canvas-wrap');
              return {noSplit: c.classList.contains('no-split'),
                      splitActive: document.querySelector('#btn-split').classList.contains('active'),
                      handle: getComputedStyle(document.querySelector('#split-handle')).display};
            })()""")
            self.check("分屏模式恢复左侧原片 / 右侧成片与可拖拽分割线",
                       not split_ui["noSplit"] and split_ui["splitActive"] and split_ui["handle"] != "none", split_ui)
            cdp.js("document.querySelector('.compare-btn[data-compare=\"developed\"]').click()")

            # 7c) 图像右键菜单（Camera Raw / Photoshop 风格 + 经典 Win7 菜单）
            ctx_ui = cdp.js("""(() => {
              const img = document.querySelector('#img-developed');
              const r = img.getBoundingClientRect();
              const ev = new MouseEvent('contextmenu', {bubbles:true, cancelable:true,
                clientX: Math.round(r.left + r.width * 0.55), clientY: Math.round(r.top + r.height * 0.45)});
              img.dispatchEvent(ev);
              const m = document.querySelector('#ctx-menu');
              const mr = m.getBoundingClientRect();
              return {
                prevented: ev.defaultPrevented,
                open: !m.classList.contains('hidden'),
                items: [...m.querySelectorAll('.ctx-item')].map(x => x.textContent.trim()),
                rows: m.querySelectorAll('.ctx-row').length,
                inView: mr.left >= 0 && mr.top >= 0 && mr.right <= window.innerWidth + 1 && mr.bottom <= window.innerHeight + 1,
                rect: [mr.left, mr.top, mr.width, mr.height],
              };
            })()""")
            self.check("图片右键弹出经典样式上下文菜单（缩放/对比/导出/标记）",
                       ctx_ui["prevented"] and ctx_ui["open"] and ctx_ui["rows"] == 3 and ctx_ui["inView"]
                       and any("适应窗口" in s for s in ctx_ui["items"])
                       and any("查看原片（未调整）" in s for s in ctx_ui["items"])
                       and any("导出当前照片…" in s for s in ctx_ui["items"]),
                       {**ctx_ui, "items": ctx_ui["items"][:9]})
            self.shot(cdp, "17_context_menu_canvas.png")
            cdp.js("document.querySelector('#ctx-menu .ctx-stars .ctx-mini[data-value=\"4\"]').click()")
            active_id = self.get_state().get("active_id")
            self.wait_state(lambda s: next((it for it in s.get("library", []) if it.get("id") == active_id), {}).get("rating") == 4)
            cdp.js("document.querySelector('#fs-filter button[data-filter=\"all\"]').click()")
            self.wait_js(cdp, "document.querySelector('#ctx-menu').classList.contains('hidden') && document.querySelectorAll('#filmstrip-track .fs-item.active .fs-star.on').length === 4")
            self.check("右键菜单星级直接写入图库并同步缩略图", True, "demo rating=4")

            thumb_ctx = cdp.js("""(() => {
              const items = [...document.querySelectorAll('#filmstrip-track .fs-item')];
              const other = items.find(el => !el.classList.contains('active'));
              const ev = new MouseEvent('contextmenu', {bubbles:true, cancelable:true, clientX: 520, clientY: 900});
              other.dispatchEvent(ev);
              const m = document.querySelector('#ctx-menu');
              const openBtn = m.querySelector('[data-ctx-act="open"]');
              const res = {
                prevented: ev.defaultPrevented,
                open: !m.classList.contains('hidden'),
                hasOpen: !!openBtn && !openBtn.disabled,
                hasRemove: !!m.querySelector('[data-ctx-act="remove"]'),
                rows: m.querySelectorAll('.ctx-row').length,
              };
              document.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true}));
              res.closedAfterEsc = m.classList.contains('hidden');
              return res;
            })()""")
            self.check("缩略图右键菜单支持打开/标记/移除，Esc 可关闭",
                       thumb_ctx["prevented"] and thumb_ctx["open"] and thumb_ctx["hasOpen"]
                       and thumb_ctx["hasRemove"] and thumb_ctx["rows"] == 3 and thumb_ctx["closedAfterEsc"], thumb_ctx)

            # 7d) 像素蛋糕式胶片条：卡片、星级、旗标、色标、筛选、排序
            cdp.js("document.querySelector('#filmstrip-track .fs-item.active .fs-star[data-star=\"5\"]').click()")
            self.wait_state(lambda s: next((it for it in s.get("library", []) if it.get("id") == active_id), {}).get("rating") == 5)
            self.wait_js(cdp, "document.querySelectorAll('#filmstrip-track .fs-item.active .fs-star.on').length === 5")
            cdp.js("document.dispatchEvent(new KeyboardEvent('keydown', {key:'p', bubbles:true}))")
            self.wait_state(lambda s: next((it for it in s.get("library", []) if it.get("id") == active_id), {}).get("flag") == "pick")
            cdp.js("document.dispatchEvent(new KeyboardEvent('keydown', {key:'7', bubbles:true}))")
            self.wait_state(lambda s: next((it for it in s.get("library", []) if it.get("id") == active_id), {}).get("color_label") == "yellow")
            self.wait_js(cdp, "!!document.querySelector('#filmstrip-track .fs-item.active .fs-flag.pick') && document.querySelector('#filmstrip-track .fs-item.active').dataset.color === 'yellow'")
            film_ui = cdp.js("""(() => {
              const active = document.querySelector('#filmstrip-track .fs-item.active');
              const thumb = active.querySelector('.fs-thumb').getBoundingClientRect();
              const star = active.querySelector('.fs-star');
              const dot = active.querySelector('.fs-label-dot');
              return {
                cards: document.querySelectorAll('#filmstrip-track .fs-item').length,
                starsPerCard: active.querySelectorAll('.fs-star').length,
                starsOn: active.querySelectorAll('.fs-star.on').length,
                thumbW: Math.round(thumb.width), thumbH: Math.round(thumb.height),
                flag: active.querySelector('.fs-flag.pick')?.textContent.trim() || '',
                color: active.dataset.color || '',
                dotVisible: getComputedStyle(dot).display !== 'none',
                starSize: parseFloat(getComputedStyle(star).fontSize || '0'),
                filterBtns: document.querySelectorAll('#fs-filter .fs-filter-btn').length,
                sortOptions: document.querySelectorAll('#fs-sort option').length,
                scrollBtns: !!document.querySelector('#fs-scroll-left') && !!document.querySelector('#fs-scroll-right'),
              };
            })()""")
            self.check("胶片条已升级为像素蛋糕式卡片（大缩略图/五星/旗标/色标/筛选/排序）",
                       film_ui["cards"] == 2 and film_ui["starsPerCard"] == 5 and film_ui["starsOn"] == 5
                       and film_ui["thumbW"] >= 100 and film_ui["thumbH"] >= 64
                       and film_ui["flag"] == "⚑" and film_ui["color"] == "yellow" and film_ui["dotVisible"]
                       and film_ui["filterBtns"] == 4 and film_ui["sortOptions"] == 4 and film_ui["scrollBtns"],
                       film_ui)
            cdp.js("document.querySelector('#fs-filter button[data-filter=\"pick\"]').click()")
            pick_ui = cdp.js("""(() => ({
              shown: document.querySelectorAll('#filmstrip-track .fs-item').length,
              names: [...document.querySelectorAll('#filmstrip-track .fs-item .fs-name')].map(x => x.textContent.trim()),
            }))()""")
            self.check("胶片条「留用」筛选只显示留用照片", pick_ui["shown"] == 1 and pick_ui["names"] == ["demo_848.fff"], pick_ui)
            self.shot(cdp, "17_filmstrip_marks.png")
            sort_ui = cdp.js("""(() => {
              document.querySelector('#fs-filter button[data-filter="all"]').click();
              const sel = document.querySelector('#fs-sort');
              sel.value = 'name'; sel.dispatchEvent(new Event('change', {bubbles:true}));
              return {shown: document.querySelectorAll('#filmstrip-track .fs-item').length, value: sel.value};
            })()""")
            self.check("胶片条排序（文件名）与筛选恢复全部", sort_ui["shown"] == 2 and sort_ui["value"] == "name", sort_ui)
            cdp.js("(() => { const s=document.querySelector('#fs-sort'); s.value='order'; s.dispatchEvent(new Event('change',{bubbles:true})); })()")

            # 8a) 批量自动校正（点击工具栏按钮，等待进度轮询完成）
            cdp.js("document.querySelector('#btn-batch-auto').click()")
            time.sleep(0.25)
            confirm_auto = cdp.js("""(() => {
              const m = document.querySelector('#modal-confirm');
              if (!m || m.classList.contains('hidden')) return false;
              document.querySelector('#confirm-ok').click(); return true;
            })()""")
            self.wait_js(cdp, "[...document.querySelectorAll('.toast')].some(t => t.textContent.includes('批量自动校正完成'))", timeout=120)
            time.sleep(0.4)
            st_auto = self.get_state()
            lib_auto = st_auto.get("library") or []
            auto_toasts = cdp.js("[...document.querySelectorAll('.toast')].map(t => t.textContent.trim())")
            self.check("批量自动校正：2 张均完成并写入各自设置",
                       len(lib_auto) == 2 and all(it.get("edited") for it in lib_auto)
                       and any("批量自动校正完成" in t for t in auto_toasts),
                       f"edited={[it.get('edited') for it in lib_auto]} toasts={auto_toasts} confirm={confirm_auto}")

            # 8b) 批量导出对话框：默认 JPEG Q98 4:4:4，实际导出 2 张到临时目录
            batch_out = Path(__file__).resolve().parent.parent / ".build" / "ui_batch_out"
            shutil.rmtree(batch_out, ignore_errors=True)
            cdp.js("document.querySelector('#btn-batch-export').click()")
            self.wait_js(cdp, "!document.querySelector('#modal-batch-export').classList.contains('hidden')")
            time.sleep(0.25)
            batch_ui = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              return {
                format: q('#batch-format-seg button.active')?.dataset.format || '',
                bits: q('#batch-bits-seg button.active')?.dataset.bits || '',
                bit16disabled: !!q('#batch-bits-seg button[data-bits="16"]')?.disabled,
                quality: q('#batch-quality')?.value || '',
                qualityVal: (q('#batch-quality-val')?.textContent || '').trim(),
                hint: (q('#batch-bits-hint')?.textContent || ''),
                startLabel: (q('#batch-start-label')?.textContent || '').trim(),
                dialogBg: getComputedStyle(q('#modal-batch-export .dialog')).backgroundColor,
                countText: (q('#batch-count-text')?.textContent || '').trim(),
                openVisible: q('#batch-open-dir')?.offsetParent !== null,
              };
            })()""")
            self.check("批量导出默认 JPEG · Q98 · 4:4:4，JPEG 禁用 16-bit",
                       batch_ui["format"] == "jpg" and batch_ui["bits"] == "8" and batch_ui["bit16disabled"]
                       and batch_ui["quality"] == "98" and batch_ui["qualityVal"] == "98"
                       and "4:4:4" in batch_ui["hint"] and "JPEG" in batch_ui["startLabel"]
                       and batch_ui["dialogBg"] == "rgb(240, 240, 240)" and "2 张" in batch_ui["countText"]
                       and not batch_ui["openVisible"],
                       batch_ui)
            self.shot(cdp, "17_batch_export_modal.png")
            png16_ui = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              q('#batch-format-seg button[data-format="png"]').click();
              const b16 = q('#batch-bits-seg button[data-bits="16"]');
              const pngBefore = { disabled: !!b16.disabled, hint: (q('#batch-bits-hint')?.textContent || '') };
              b16.click();
              const pngAfter = {
                bits: q('#batch-bits-seg button.active')?.dataset.bits || '',
                hint: (q('#batch-bits-hint')?.textContent || ''),
                label: (q('#batch-start-label')?.textContent || '').trim(),
                disabled: !!b16.disabled,
              };
              q('#batch-format-seg button[data-format="jpg"]').click();
              const jpgAfter = {
                bits: q('#batch-bits-seg button.active')?.dataset.bits || '',
                disabled: !!q('#batch-bits-seg button[data-bits="16"]')?.disabled,
              };
              return { pngBefore, pngAfter, jpgAfter };
            })()""")
            self.check("批量导出 PNG 支持 16-bit，切回 JPEG 自动回到 8-bit 并禁用 16-bit",
                       not png16_ui["pngBefore"]["disabled"] and "16-bit" in png16_ui["pngBefore"]["hint"]
                       and not png16_ui["pngAfter"]["disabled"] and png16_ui["pngAfter"]["bits"] == "16"
                       and "16-bit" in png16_ui["pngAfter"]["hint"] and "PNG" in png16_ui["pngAfter"]["label"]
                       and "16-bit" in png16_ui["pngAfter"]["label"]
                       and png16_ui["jpgAfter"]["bits"] == "8" and png16_ui["jpgAfter"]["disabled"],
                       png16_ui)
            cdp.js("(() => { const i = document.querySelector('#batch-out-dir');"
                   f" i.value = {json.dumps(str(batch_out))};"
                   " i.dispatchEvent(new Event('input', {bubbles: true}));"
                   " document.querySelector('#batch-start-export').click(); })()")
            self.wait_js(cdp, "!document.querySelector('#batch-result').classList.contains('hidden')"
                               " && document.querySelector('#batch-progress').classList.contains('hidden')", timeout=150)
            time.sleep(0.4)
            batch_done = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              const box = q('#batch-result');
              return {
                text: box.innerText.replace(/\\s+/g, ' ').trim().slice(0, 500),
                rows: box.querySelectorAll('.br-row').length,
                okRows: box.querySelectorAll('.br-row:not(.fail)').length,
                chips: [...box.querySelectorAll('.br-chip')].map(c => c.textContent.trim()),
                openVisible: !q('#batch-open-dir').hidden,
                outDir: q('#batch-open-dir').dataset.path || '',
              };
            })()""")
            batch_files = sorted(batch_out.glob("*.jpg"))
            try:
                from PIL import Image as _PILImage
                _sizes = [(_PILImage.open(f).size, f.stat().st_size) for f in batch_files]
            except Exception:
                _sizes = []
            self.check("批量导出 2 张 JPEG，结果卡逐张列出并给出打开目录入口",
                       batch_done["rows"] == 2 and batch_done["okRows"] == 2 and batch_done["openVisible"]
                       and len(batch_files) == 2 and all(sz >= 400_000 for _, sz in _sizes)
                       and all(sz in ((2244, 1683), (2244, 2244)) for sz, _ in _sizes)
                       and "2 张" in batch_done["text"] and "4:4:4" in batch_done["text"],
                       f"{batch_done['text'][:160]} · files={[(p.name, p.stat().st_size) for p in batch_files]} · sizes={_sizes}")
            self.shot(cdp, "18_batch_export_result.png")
            self.wait_js(cdp, "document.querySelectorAll('#filmstrip-track .fs-item .fs-exported').length === 2")
            st_exp = self.get_state()
            self.check("导出完成后图库与缩略图显示「已导出」徽标",
                       all(it.get("exported") for it in st_exp.get("library") or [])
                       and cdp.js("document.querySelectorAll('#filmstrip-track .fs-item .fs-exported').length") == 2,
                       [it.get("exported") for it in st_exp.get("library") or []])
            cdp.js("document.querySelector('#batch-close-btn').click()")
            self.wait_js(cdp, "document.querySelector('#modal-batch-export').classList.contains('hidden')")

            # 8c) 清空图库确认框：取消必须不改变图库
            cdp.js("document.querySelector('#fs-clear').click()")
            self.wait_js(cdp, "!document.querySelector('#modal-confirm').classList.contains('hidden')")
            confirm_ui = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              return { title: q('#confirm-title').textContent.trim(),
                       text: q('#confirm-message').textContent.trim(), ok: q('#confirm-ok').textContent.trim(),
                       bg: getComputedStyle(q('#modal-confirm .dialog')).backgroundColor };
            })()""")
            cdp.js("document.querySelector('#confirm-cancel').click()")
            self.wait_js(cdp, "document.querySelector('#modal-confirm').classList.contains('hidden')")
            st_after_cancel = self.get_state()
            self.check("清空图库使用经典确认框，取消后图库保留 2 张",
                       "清空" in confirm_ui["title"] and "不会被删除" in confirm_ui["text"]
                       and len(st_after_cancel.get("library") or []) == 2
                       and confirm_ui["bg"] == "rgb(240, 240, 240)", confirm_ui)

            # 9) 打开“关于”，截图
            cdp.js("document.querySelector('#btn-about').click()")
            self.wait_js(cdp, "!document.querySelector('#modal-about').classList.contains('hidden')")
            self.wait_js(cdp, "document.querySelectorAll('#about-facts .fact, #about-facts > *').length >= 2")
            time.sleep(0.4)
            about = cdp.js("""(() => {
              const m = document.querySelector('#modal-about');
              return {text: m.innerText.replace(/\\s+/g, ' ').trim().slice(0, 260), version: document.querySelector('#about-version').textContent.trim()};
            })()""")
            self.check("关于对话框含洁净室声明", "洁净室" in about["text"] or "clean" in about["text"].lower(), about["text"][:120])
            self.check(f"关于对话框显示 v{__version__}", about["version"] == f"v{__version__}", about["version"])
            self.shot(cdp, "05_about.png")
            cdp.js("document.querySelector('#modal-about').querySelector('[data-close]').click()")

            # 9b) 浅色 / 深色 / 自适应三态外观主题
            light0 = cdp.js("""(() => ({
              theme: document.documentElement.dataset.theme,
              mode: document.documentElement.dataset.themeMode,
              label: document.querySelector('#btn-theme-label').textContent.trim(),
              bg: getComputedStyle(document.querySelector('.left-panel')).backgroundColor,
            }))()""")
            self.check("默认外观为经典浅色",
                       light0["theme"] == "light" and light0["mode"] == "light"
                       and light0["bg"] == "rgb(240, 240, 240)", light0)
            cdp.js("document.querySelector('#btn-theme-cycle').click()")
            self.wait_js(cdp, "document.documentElement.dataset.theme === 'dark' && document.documentElement.dataset.themeMode === 'dark'")
            st_dark = self.wait_state(lambda s: s.get("theme_mode") == "dark", timeout=10)
            time.sleep(0.5)
            dark_ui = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              const cs = s => getComputedStyle(q(s));
              const hist = q('#histogram');
              let histCorner = null;
              try { histCorner = [...hist.getContext('2d').getImageData(2, 2, 1, 1).data]; } catch (e) {}
              const curve = q('#curve-canvas');
              let curveCorner = null;
              try { curveCorner = [...curve.getContext('2d').getImageData(2, 2, 1, 1).data]; } catch (e) {}
              return {
                theme: document.documentElement.dataset.theme,
                mode: document.documentElement.dataset.themeMode,
                label: q('#btn-theme-label').textContent.trim(),
                stored: localStorage.getItem('fcr.themeMode'),
                panelBg: cs('.left-panel').backgroundColor,
                inputBg: cs('#s-highlight').backgroundColor,
                menuBg: cs('.menubar').backgroundColor,
                histBg: cs('.hist-box').backgroundColor,
                histCorner, curveCorner,
              };
            })()""")
            self.check("深色主题即时生效并持久化到服务端/本地",
                       dark_ui["theme"] == "dark" and dark_ui["mode"] == "dark"
                       and dark_ui["label"] == "深色" and dark_ui["stored"] == "dark"
                       and dark_ui["panelBg"] == "rgb(43, 43, 43)"
                       and dark_ui["menuBg"] == "rgb(43, 43, 43)"
                       and (dark_ui["histCorner"] is None or max(dark_ui["histCorner"][:3]) < 90)
                       and (dark_ui["curveCorner"] is None or max(dark_ui["curveCorner"][:3]) < 90)
                       and st_dark["theme_mode"] == "dark", dark_ui)
            self.shot(cdp, "19_theme_dark.png")
            # 深色下查看菜单三项主题选项与勾选状态
            cdp.js("document.querySelector('.menu-btn[data-menu=\"view\"]').click()")
            self.wait_js(cdp, "!document.querySelector('.menu-drop[data-menu-panel=\"view\"]').classList.contains('hidden')")
            time.sleep(0.25)
            theme_menu = cdp.js("""(() => ({
              count: document.querySelectorAll('.theme-item').length,
              checked: (document.querySelector('.theme-item.checked') || {}).dataset?.themeCmd || '',
              labels: [...document.querySelectorAll('.theme-item')].map(x => x.textContent.trim()),
              bg: getComputedStyle(document.querySelector('.menu-drop[data-menu-panel=\"view\"]')).backgroundColor,
            }))()""")
            self.check("查看菜单提供浅色/深色/自适应三项并勾选当前项",
                       theme_menu["count"] == 3 and theme_menu["checked"] == "dark"
                       and "浅色" in theme_menu["labels"][0] and "深色" in theme_menu["labels"][1]
                       and "自适应" in theme_menu["labels"][2]
                       and theme_menu["bg"] != "rgb(240, 240, 240)", theme_menu)
            self.shot(cdp, "20_theme_dark_view_menu.png")
            cdp.js("document.body.click()")
            # 深色下导入弹窗与曲线工具窗
            cdp.js("document.querySelector('#btn-open').click()")
            self.wait_js(cdp, "!document.querySelector('#modal-open').classList.contains('hidden')")
            time.sleep(0.3)
            dark_dialog = cdp.js("""(() => {
              const q = s => document.querySelector(s);
              return {
                dlgBg: getComputedStyle(q('#modal-open .dialog')).backgroundColor,
                titleBg: getComputedStyle(q('#modal-open .dlg-titlebar')).backgroundColor,
                btnBg: getComputedStyle(q('#open-browse-btn')).backgroundColor,
                text: getComputedStyle(q('#modal-open .dialog')).color,
              };
            })()""")
            self.check("深色主题覆盖导入弹窗（经典控件造型不变）",
                       dark_dialog["dlgBg"] == "rgb(43, 43, 43)"
                       and dark_dialog["text"] != "rgb(0, 0, 0)", dark_dialog)
            self.shot(cdp, "21_theme_dark_import.png")
            cdp.js("document.querySelector('#modal-open').querySelector('[data-close]').click()")
            self.wait_js(cdp, "document.querySelector('#modal-open').classList.contains('hidden')")
            # 切到自适应：跟随 Windows 系统主题（当前测试机为浅色），再切回浅色
            cdp.js("document.querySelector('#btn-theme-cycle').click()")
            self.wait_js(cdp, "document.documentElement.dataset.themeMode === 'auto'")
            st_auto = self.wait_state(lambda s: s.get("theme_mode") == "auto", timeout=10)
            time.sleep(0.5)
            auto_ui = cdp.js("""(() => {
              const sys = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
              return {
                theme: document.documentElement.dataset.theme,
                mode: document.documentElement.dataset.themeMode,
                label: document.querySelector('#btn-theme-label').textContent.trim(),
                title: document.querySelector('#btn-theme-cycle').title,
              };
            })()""")
            expected_auto = "dark" if st_auto.get("system_dark") is True else "light"
            self.check("自适应主题跟随系统并显示当前解析结果",
                       auto_ui["mode"] == "auto" and auto_ui["label"].startswith("自适应")
                       and (st_auto.get("system_dark") is None or auto_ui["theme"] == expected_auto),
                       f"{auto_ui} system_dark={st_auto.get('system_dark')}")
            # 通过查看菜单切回浅色
            cdp.js("document.querySelector('.menu-btn[data-menu=\"view\"]').click()")
            self.wait_js(cdp, "!document.querySelector('.menu-drop[data-menu-panel=\"view\"]').classList.contains('hidden')")
            cdp.js("document.querySelector('.theme-item[data-theme-cmd=\"light\"]').click()")
            self.wait_js(cdp, "document.documentElement.dataset.theme === 'light' && document.documentElement.dataset.themeMode === 'light'")
            self.wait_state(lambda s: s.get("theme_mode") == "light", timeout=10)
            time.sleep(0.4)
            light1 = cdp.js("""(() => ({
              theme: document.documentElement.dataset.theme,
              bg: getComputedStyle(document.querySelector('.left-panel')).backgroundColor,
              label: document.querySelector('#btn-theme-label').textContent.trim(),
              menuOpen: !document.querySelector('.menu-drop[data-menu-panel=\"view\"]').classList.contains('hidden'),
            }))()""")
            self.check("从菜单切回浅色并恢复经典配色",
                       light1["theme"] == "light" and light1["bg"] == "rgb(240, 240, 240)"
                       and light1["label"] == "浅色" and not light1["menuOpen"], light1)

            # 9) 页面 JS 异常检查
            errs = cdp.js("window.__fcrErrors || []")
            self.check("页面无未捕获 JS 异常", not errs, "; ".join(map(str, errs))[:300])

            failed = [c for c in self.checks if not c["ok"]]
            print(f"\nUI 冒烟：{len(self.checks) - len(failed)}/{len(self.checks)} 通过，截图 {len(self.shots)} 张")
            print("SHOTS_JSON=" + json.dumps(self.shots, ensure_ascii=False))
            return 1 if failed else 0
        finally:
            if cdp is not None:
                cdp.close()
            if proc is not None:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            shutil.rmtree(profile, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="FlexColor Reborn 浏览器 UI 冒烟测试")
    ap.add_argument("--server", default="http://127.0.0.1:8765")
    ap.add_argument("--out", default="assets/screenshots")
    args = ap.parse_args()
    out = Path(args.out)
    if not out.is_absolute():
        out = Path(__file__).resolve().parent.parent / out
    return Runner(args.server, out).run()


if __name__ == "__main__":
    sys.exit(main())