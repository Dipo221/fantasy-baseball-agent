"""Demo 影片：用無頭 Chrome 錄下本機聯盟版網站的實際操作（CDP screencast，1920×1080）。

用法（先在另一個終端機啟動本機聯盟版：SHARED_GEMINI_FREE_KEY=… .venv/bin/python app_league.py → http://127.0.0.1:7861）：
    python slides/video/record_site.py ask|chart|recap 輸出資料夾
需要 websocket-client（pip install websocket-client）。
輸出：frames/000001.jpg …、frames.json（每張的時間）、events.json（按下送出、回答完成等時間點，剪輯時用來快轉）。
畫面上的黃色圓點是假游標（無頭 Chrome 沒有游標），讓觀眾看得出點了哪裡。
"""
import base64
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websocket

URL = "http://127.0.0.1:7861"
W, H, ZOOM = 1920, 1080, 1.6        # screencast 只照 CSS 像素輸出（deviceScaleFactor 沒用），所以改成 1920 寬的視窗＋整頁 CSS zoom：
                                    # 版面等於 1200 寬、字放大 1.6 倍，畫面是真的 1920×1080（12-18 實測）

CURSOR_JS = """(() => {
  if (document.getElementById('fakecursor')) return;
  const c = document.createElement('div'); c.id = 'fakecursor';
  c.style.cssText = 'position:fixed;left:900px;top:420px;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;' +
    'background:rgba(255,196,0,.6);border:3px solid #fff;box-shadow:0 0 0 2px rgba(0,0,0,.45),0 0 18px rgba(255,196,0,.8);' +
    'z-index:2147483647;pointer-events:none;transition:left .7s ease,top .7s ease,transform .18s ease,opacity .5s';
  document.body.appendChild(c);
  // 找「文字以 txt 開頭」的最內層元素（段落裡有 <br> 時 children 不是 0，用文字節點找）
  window.__find = (txt) => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) if (w.currentNode.textContent.trim().startsWith(txt)) return w.currentNode.parentElement; return null; };
})()"""


class Recorder:
    def __init__(self, out):
        self.out = Path(out)
        (self.out / "frames").mkdir(parents=True, exist_ok=True)
        self.frames, self.events, self.n = [], [], 0
        port = 9351
        self.proc = subprocess.Popen(["google-chrome", "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={W},{H}",
                                      f"--remote-debugging-port={port}", "--remote-allow-origins=*",
                                      f"--user-data-dir={tempfile.mkdtemp()}", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                break
            except Exception:
                time.sleep(0.2)
        self.ws = websocket.create_connection(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"], suppress_origin=True)
        self.recording = False

    # ---- CDP ----
    def _handle(self, msg):
        if msg.get("method") == "Page.screencastFrame":
            p = msg["params"]
            self.n += 1
            name = f"{self.n:06d}.jpg"
            (self.out / "frames" / name).write_bytes(base64.b64decode(p["data"]))
            self.frames.append([name, p["metadata"]["timestamp"]])
            self._send("Page.screencastFrameAck", sessionId=p["sessionId"])

    def _send(self, method, **params):
        self.n_id = getattr(self, "n_id", 0) + 1
        self.ws.send(json.dumps({"id": self.n_id, "method": method, "params": params}))
        return self.n_id

    def call(self, method, **params):
        i = self._send(method, **params)
        self.ws.settimeout(30)
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == i:
                return m.get("result", m.get("error"))
            self._handle(m)

    def pump(self, sec):
        """等 sec 秒，期間持續收畫面。"""
        end = time.time() + sec
        self.ws.settimeout(0.05)
        while time.time() < end:
            try:
                self._handle(json.loads(self.ws.recv()))
            except websocket.WebSocketTimeoutException:
                pass

    def ev(self, js):
        r = self.call("Runtime.evaluate", expression=js, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    # ---- 操作 ----
    def open(self):
        self.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)
        self.call("Page.enable")
        self.call("Page.navigate", url=URL)
        time.sleep(10)
        self.ev(f"document.documentElement.style.zoom = '{ZOOM}'")
        time.sleep(1)
        self.ev(CURSOR_JS)
        time.sleep(0.5)

    def start(self):
        self.call("Page.startScreencast", format="jpeg", quality=88, maxWidth=W, maxHeight=H, everyNthFrame=1)
        self.t0 = time.time()
        self.mark("start")
        self.pump(1.2)

    def stop(self):
        self.mark("end")
        self.call("Page.stopScreencast")
        (self.out / "frames.json").write_text(json.dumps(self.frames))
        (self.out / "events.json").write_text(json.dumps(self.events, ensure_ascii=False))
        self.proc.terminate()
        print(f"{len(self.frames)} 張畫面、{self.events[-1][1] - self.events[0][1]:.1f} 秒；事件：",
              [(e[0], round(e[1] - self.events[0][1], 1)) for e in self.events])

    def mark(self, name):
        self.events.append([name, time.time()])

    def center(self, js_el, block="center"):
        """元素捲到畫面內，回傳中心點（CSS px）。"""
        return self.ev(f"""(async () => {{ const e = {js_el}; if (!e) return null;
            const r0 = e.getBoundingClientRect();
            if (r0.top < 60 || r0.bottom > innerHeight - 40) {{ e.scrollIntoView({{behavior: 'smooth', block: '{block}'}}); await new Promise(r => setTimeout(r, 900)); }}
            const r = e.getBoundingClientRect(); return [r.x + Math.min(r.width / 2, 260), r.y + r.height / 2]; }})()""")

    def click(self, js_el, label=None, pause=1.0):
        xy = self.center(js_el)
        if not xy:
            raise SystemExit(f"找不到要點的東西：{label or js_el}")
        self.pump(0.3)
        # getBoundingClientRect 是放大後的座標（滑鼠事件用它）；游標在放大的頁面裡，CSS 位置要除回去
        self.ev(f"(() => {{ const c = document.getElementById('fakecursor'); c.style.left = '{xy[0] / ZOOM}px'; c.style.top = '{xy[1] / ZOOM}px'; }})()")
        self.pump(0.85)
        self.ev("document.getElementById('fakecursor').style.transform = 'scale(.65)'")
        for t in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=t, x=xy[0], y=xy[1], button="left", clickCount=1)
        self.pump(0.18)
        self.ev("document.getElementById('fakecursor').style.transform = 'scale(1)'")
        if label:
            self.mark(label)
        if label and label.endswith("-open"):
            self.pump(0.25)
            self.fix_dropdown()
        self.pump(pause)

    def fix_dropdown(self):
        """Gradio 用放大後的座標設定選單清單的 top／left／width，瀏覽器又再放大一次 → 除回去（12-18 實測清單掉到下方、太寬）。"""
        print("選單清單：", self.ev(f"""(() => {{ const inp = document.activeElement; const ul = document.querySelector('div.options');      // Gradio 6：fixed 定位的 div.options
            if (!inp || !ul) return 'not found';
            const r = inp.getBoundingClientRect();
            const s = getComputedStyle(ul);
            ul.style.top = (r.bottom / {ZOOM}) + 'px'; ul.style.width = (r.width / {ZOOM}) + 'px';
            ul.style.maxHeight = ((innerHeight - r.bottom) / {ZOOM} - 20) + 'px';
            return s.position; }})()"""))

    def scroll_to(self, js_el, block="start", offset=-70, sec=1.6):
        """捲到元素（offset：元素上方留多少 CSS px）。用 scroll-margin，不自己算座標（zoom 下座標系不好混用）。"""
        found = self.ev(f"""(() => {{ const e = {js_el}; if (!e) return false;
            e.style.scrollMarginTop = '{-offset}px'; e.scrollIntoView({{behavior: 'smooth', block: 'start'}}); return true; }})()""")
        if not found:
            print("⚠️ 找不到要捲到的地方：", js_el[:60])
        self.pump(sec)

    def key(self, name):
        codes = {"ArrowDown": 40, "Enter": 13}
        for t in ("keyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", type=t, key=name, code=name, windowsVirtualKeyCode=codes[name])

    def scroll_by(self, total, sec):
        """慢慢往下捲 total px，花 sec 秒（給觀眾讀）。"""
        steps = int(sec * 20)
        for _ in range(steps):
            self.ev(f"window.scrollBy(0, {total / steps})")
            self.pump(sec / steps)

    def wait_answer(self, limit=240):
        self.mark("thinking")
        t = time.time()
        self.pump(4)
        while time.time() - t < limit:
            if not self.ev("!!document.querySelector('.thinking')"):
                break
            self.pump(0.5)
        self.mark("answered")
        self.pump(1.0)


BTN = lambda text: f"[...document.querySelectorAll('button')].find(b => (b.innerText || '').includes({json.dumps(text)}))"
DROPDOWN = lambda label: (f"[...document.querySelectorAll('.block')].find(b => b.textContent.includes({json.dumps(label)}) "
                          f"&& b.querySelector('input'))?.querySelector('input')")
OPTION = lambda text: f"[...document.querySelectorAll('[role=option], ul.options li')].find(li => li.innerText.includes({json.dumps(text)}))"
ANSWER = "window.__find('結論')"


def ask(r, chip, example_words):
    r.click(BTN(chip), "chip")
    ex = f"[...document.querySelectorAll('button')].find(b => {' && '.join(f'(b.innerText || \"\").includes({json.dumps(w)})' for w in example_words)})"
    r.click(ex, "example", pause=1.2)
    r.click("document.querySelector('#ask-btn')", "ask", pause=0.2)
    r.wait_answer()


def main():
    kind, out = sys.argv[1], sys.argv[2]
    r = Recorder(out)
    r.open()
    r.start()
    if kind == "ask":                      # 第 3 段：選隊伍 → 範例問題 → 問 → 回答 → Agent 每一步 → 數字核對
        r.click(DROPDOWN("我是哪一隊"), "team-open", pause=1.4)
        r.click(OPTION("Merrill Madness"), "team", pause=1.2)
        ask(r, "我這隊的整季", ["忘記調陣容"])
        r.scroll_to(ANSWER, offset=-90, sec=2.0)
        r.pump(3.0)
        r.click(BTN("Agent 每一步做了什麼") + " || [...document.querySelectorAll('.label-wrap')].find(b => b.innerText.includes('Agent 每一步'))",
                "steps", pause=1.5)
        r.scroll_to("window.__find('數字核對')", offset=-330, sec=2.0)
        r.pump(3.5)
    elif kind == "chart":                  # 第 4 段：畫圖比較
        ask(r, "畫圖", ["比較", "畫圖比較一下"])
        r.scroll_to(ANSWER, offset=-90, sec=1.8)
        r.pump(1.5)
        r.ev("document.getElementById('fakecursor').style.opacity = '0'")   # 游標不要停在圖上
        r.scroll_to("window.__find('下載回答')", offset=-6, sec=2.0)      # 圖在「下載回答」下面
        r.pump(4.0)
    elif kind == "recap":                  # 第 6 段：戰報分頁、第 16 週
        r.click("[...document.querySelectorAll('button[role=tab]')].find(b => b.innerText.trim() === '戰報')", "tab", pause=1.2)
        r.click(f"[...document.querySelectorAll('.block')].find(b => b.textContent.includes('週次') && !b.textContent.includes('對戰') "
                f"&& b.querySelector('input'))?.querySelector('input')", "week-open", pause=1.2)
        for _ in range(15):                 # 第 16 週在長清單下面，點不到 → 用鍵盤往下 15 格再 Enter（畫面上看得到清單往下走）
            r.key("ArrowDown")
            r.pump(0.16)
        r.key("Enter")
        r.mark("week")
        r.pump(4.0)
        r.scroll_to("window.__find('中立｜')", offset=-24, sec=2.0)
        r.pump(2.0)
        r.scroll_by(520, 9)
        r.pump(3.0)
    r.stop()


if __name__ == "__main__":
    main()
