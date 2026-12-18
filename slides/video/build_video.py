"""Demo 影片合成：簡報頁（段落卡）＋網站錄影（record_site.py）＋AI 旁白（edge-tts）＋燒入字幕 → slides/FantasyBaseball_demo.mp4

用法（需要 edge-tts、ffmpeg、google-chrome、pdftoppm）：
    python slides/video/build_video.py 錄影資料夾（裡面有 rec_ask、rec_chart、rec_recap）[Colab 截圖.png]
旁白文字從 slides/影片講稿.md 讀（使用者 12-18 確認過的版本）；聲音 zh-TW-YunJheNeural（使用者選）。
講稿會送到微軟的語音服務，所以稿子裡沒有名字、學號（只出現在畫面上的封面）。
"""
import asyncio
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import edge_tts

HERE = Path(__file__).resolve().parent
SLIDES = HERE.parent
REC = Path(sys.argv[1])
COLAB = Path(sys.argv[2]) if len(sys.argv) > 2 else None
WORK = REC / "build"
OUT = SLIDES / "FantasyBaseball_demo.mp4"
VOICE = "zh-TW-YunJheNeural"
FPS = 30
FF = 2.5                       # AI 思考的時間壓成幾秒（畫面標「快轉」）


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"指令失敗：{' '.join(map(str, cmd))[:300]}\n{r.stderr[-1500:]}")
    return r.stdout


def duration(f):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)]))


# ---------- 旁白 ----------
def script():
    rows = [l for l in (SLIDES / "影片講稿.md").read_text(encoding="utf-8").splitlines() if re.match(r"\| \d+ \|", l)]
    out = {}
    for l in rows:
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        out[int(cells[0])] = [s for s in re.findall(r"[^。！？]+[。！？]?", cells[-1]) if s.strip()]
    return out


async def tts_all(sentences):
    (WORK / "tts").mkdir(parents=True, exist_ok=True)
    for scene, ss in sentences.items():
        for i, s in enumerate(ss):
            f = WORK / "tts" / f"s{scene}_{i}.mp3"
            txt = f.with_suffix(".txt")
            if f.exists() and txt.exists() and txt.read_text(encoding="utf-8") == s:
                continue                                     # 同一句已經產生過
            for attempt in range(4):                         # 12-18：服務偶爾斷線（ConnectionClosedBeforeAudio），等一下再試
                try:
                    await edge_tts.Communicate(s, VOICE).save(str(f))
                    break
                except Exception as e:
                    if attempt == 3:
                        raise
                    print(f"（語音服務斷線，{3 * (attempt + 1)} 秒後重試：{type(e).__name__}）")
                    await asyncio.sleep(3 * (attempt + 1))
            txt.write_text(s, encoding="utf-8")
            await asyncio.sleep(0.4)


def chunks(sentence, limit=26):
    """字幕：長句在標點切成一行一行（libass 不會幫中文自動換行）。"""
    parts = [p for p in re.findall(r"[^，、；：]+[，、；：]?", sentence.strip()) if p]
    out, cur = [], ""
    for p in parts:
        if cur and len(cur) + len(p) > limit:
            out.append(cur)
            cur = p
        else:
            cur += p
    if cur:
        out.append(cur)
    return [re.sub(r"[，、；：。]$", "", c) for c in out]


# ---------- 畫面 ----------
def card_images():
    """PDF 第 N 頁 → 1920×1080；封面另做一張沒有「待補 YouTube」那行的。"""
    d = WORK / "cards"
    d.mkdir(parents=True, exist_ok=True)
    pdf = SLIDES / "FantasyBaseball_期末簡報.pdf"
    for page in (3, 4, 7, 10, 12):
        if not (d / f"p{page}.png").exists():
            run(["pdftoppm", "-r", "144", "-f", str(page), "-l", str(page), "-singlefile", "-png", str(pdf), str(d / f"p{page}")])
    html = (SLIDES / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'\s*<span class="k">▶ Demo 影片</span><span[^>]*>.*?</span>(?=\s*<span class="k">)', "", html, flags=re.S)
    html = html.replace("<head>", f'<head><base href="{SLIDES.as_uri()}/">', 1)
    tmp = WORK / "cover.html"
    tmp.write_text(html, encoding="utf-8")
    # 直接截圖的可視範圍不到 720 高（下方露出灰底）→ 跟簡報一樣印成 PDF 再取第 1 頁
    run(["google-chrome", "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={tempfile.mkdtemp()}",
         "--virtual-time-budget=5000", f"--print-to-pdf={WORK / 'cover.pdf'}", tmp.as_uri()])
    run(["pdftoppm", "-r", "144", "-f", "1", "-l", "1", "-singlefile", "-png", str(WORK / "cover.pdf"), str(d / "cover")])
    return d


def still(img, sec, out):
    run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", f"{sec:.3f}", "-i", str(img),
         "-vf", f"scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x0f1b2d,fps={FPS},format=yuv420p",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", str(out)])


class Rec:
    """錄影的一段：segments = [(原始開始, 原始結束, 輸出長度或 None＝照速度)]，speed 是一般片段的倍速。"""

    def __init__(self, name, segments):
        d = REC / name
        self.dir = d
        self.frames = json.loads((d / "frames.json").read_text())
        ev = json.loads((d / "events.json").read_text())
        self.t0 = ev[0][1]
        self.ev = {e[0]: e[1] - self.t0 for e in ev}
        self.segs = []                                   # (a, b, factor) factor＝輸出秒數/原始秒數
        for a, b, spec in segments:
            a, b = self.t(a), self.t(b)
            factor = (spec[1] / (b - a)) if spec[0] == "len" else 1 / spec[1]
            self.segs.append((a, b, factor, spec[0] == "len"))

    def t(self, x):
        """數字＝原始秒數；字串＝事件名稱＋可選的秒數偏移（"ask+1.4"、"answered-0.4"；事件名稱本身可以有連字號，如 "team-open"）。"""
        if isinstance(x, (int, float)):
            return x
        name, off = re.match(r"^(.*?)([+-]\d+(?:\.\d+)?)?$", x).groups()
        return self.ev[name] + (float(off) if off else 0)

    def out_time(self, x):
        """原始時間 → 輸出時間。"""
        x, acc = self.t(x), 0.0
        for a, b, f, _ in self.segs:
            if x <= b:
                return acc + max(0, x - a) * f
            acc += (b - a) * f
        return acc

    def fast_ranges(self):
        acc, out = 0.0, []
        for a, b, f, fast in self.segs:
            if fast:
                out.append((acc, acc + (b - a) * f))
            acc += (b - a) * f
        return out

    def length(self):
        return sum((b - a) * f for a, b, f, _ in self.segs)

    def render(self, out, hold=0.0):
        """VFR 畫面 → concat 清單（每張畫面顯示到下一張）→ 30fps。"""
        ts = [(n, t - self.t0) for n, t in self.frames]
        lines, cur = [], 0
        for a, b, f, _ in self.segs:
            cur = max([i for i, (_, t) in enumerate(ts) if t <= a] or [0])     # a 那一刻畫面上的那張
            t = a
            while t < b - 1e-6:
                nxt = ts[cur + 1][1] if cur + 1 < len(ts) else float("inf")
                end = min(nxt, b)
                if end > t:
                    lines.append(f"file '{self.dir / 'frames' / ts[cur][0]}'\nduration {(end - t) * f:.4f}")
                t = end
                if nxt <= b:
                    cur += 1
        if hold > 0:
            lines.append(f"file '{self.dir / 'frames' / ts[cur][0]}'\nduration {hold:.4f}")
        lines.append(f"file '{self.dir / 'frames' / ts[cur][0]}'")
        lst = out.with_suffix(".txt")
        lst.write_text("\n".join(lines))
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
             "-vf", f"fps={FPS},scale=1920:1080,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "18", str(out)])


# ---------- 合成 ----------
def ass_time(t):
    h, t = divmod(t, 3600)
    m, s = divmod(t, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def main():
    sents = script()
    asyncio.run(tts_all(sents))
    lens = {(s, i): duration(WORK / "tts" / f"s{s}_{i}.mp3") for s, ss in sents.items() for i in range(len(ss))}
    cards = card_images()
    cover = cards / "cover.png"

    ask = Rec("rec_ask", [(0.8, "ask+1.4", ("speed", 1.2)), ("ask+1.4", "answered-0.4", ("len", FF)), ("answered-0.4", "end-1.0", ("speed", 1.0))])
    chart = Rec("rec_chart", [(1.6, "ask+1.4", ("speed", 1.3)), ("ask+1.4", "answered-0.4", ("len", FF)), ("answered-0.4", "end-0.6", ("speed", 1.1))])
    recap = Rec("rec_recap", [(1.0, "week+0.6", ("speed", 1.2)), ("week+0.6", "end-0.8", ("speed", 1.45))])

    # 每段：畫面（cards：[(第幾句開始換這張, 圖)] 或 rec）＋每句旁白的對齊時間（輸出時間；None＝接在上一句後面）
    plan = [
        dict(n=1, cards=[(0, cover)]),
        dict(n=2, cards=[(0, cards / "p3.png"), (2, cards / "p4.png")]),
        dict(n=3, rec=ask, anchors=[0.3, ask.out_time("team-open"), ask.out_time("ask"), ask.out_time("steps")]),
        dict(n=4, rec=chart, anchors=[chart.out_time("answered")]),
        dict(n=5, cards=[(0, cards / "p10.png")]),
        dict(n=6, rec=recap, anchors=[0.3, recap.out_time("week")]),
        dict(n=7, cards=[(0, cards / "p7.png"), (1, cards / "p12.png")]),
        dict(n=8, cards=[(0, COLAB if COLAB else cover), (1, cover)]),
    ]
    clips, cues, fast_marks, t_global = [], [], [], 0.0
    for sc in plan:
        n, ss = sc["n"], sents[sc["n"]]
        starts, t = [], 0.4
        for i in range(len(ss)):
            a = (sc.get("anchors") or [None] * len(ss))[i] if i < len(sc.get("anchors") or []) else None
            t = max(t, a if a is not None else 0)
            starts.append(t)
            t += lens[(n, i)] + 0.25
        narr_end = t + 0.5
        if "rec" in sc:
            rec = sc["rec"]
            length = max(rec.length(), narr_end)
            rec.render(WORK / f"v{n}.mp4", hold=length - rec.length())
            fast_marks += [(t_global + a, t_global + b) for a, b in rec.fast_ranges()]
        else:
            length = narr_end + 0.3
            parts = []
            for k, (from_sentence, img) in enumerate(sc["cards"]):
                a = 0 if k == 0 else starts[from_sentence] - 0.15
                b = length if k == len(sc["cards"]) - 1 else starts[sc["cards"][k + 1][0]] - 0.15
                p = WORK / f"v{n}_{k}.mp4"
                still(img, b - a, p)
                parts.append(p)
            lst = WORK / f"v{n}.txt"
            lst.write_text("\n".join(f"file '{p}'" for p in parts))
            run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(WORK / f"v{n}.mp4")])
        # 旁白：每句放在對齊時間
        ins, filt = [], []
        for i in range(len(ss)):
            ins += ["-i", str(WORK / "tts" / f"s{n}_{i}.mp3")]
            filt.append(f"[{i}]adelay={int(starts[i] * 1000)}|{int(starts[i] * 1000)}[a{i}]")
        filt.append("".join(f"[a{i}]" for i in range(len(ss))) + f"amix=inputs={len(ss)}:normalize=0,apad,atrim=0:{length:.3f},"
                    f"aformat=sample_rates=48000:channel_layouts=stereo[out]")
        run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", ";".join(filt), "-map", "[out]", "-c:a", "pcm_s16le", str(WORK / f"a{n}.wav")])
        run(["ffmpeg", "-y", "-v", "error", "-i", str(WORK / f"v{n}.mp4"), "-i", str(WORK / f"a{n}.wav"), "-t", f"{length:.3f}",
             "-vf", f"fade=t=in:st=0:d=0.35,fade=t=out:st={length - 0.3:.3f}:d=0.3", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-c:a", "aac", "-b:a", "192k", str(WORK / f"scene{n}.mp4")])
        for i, s in enumerate(ss):                       # 字幕：句子依字數分配時間
            cs = chunks(s)
            total = sum(len(c) for c in cs)
            t = starts[i]
            for c in cs:
                d = lens[(n, i)] * len(c) / total
                cues.append((t_global + t, t_global + t + d, c))
                t += d
        clips.append(WORK / f"scene{n}.mp4")
        print(f"第 {n} 段：{length:5.1f} 秒")
        t_global += length

    lst = WORK / "all.txt"
    lst.write_text("\n".join(f"file '{c}'" for c in clips))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(WORK / "joined.mp4")])
    ass = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080", "WrapStyle: 2", "",
           "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
           "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
           "Style: Sub,Noto Sans CJK TC,54,&H00FFFFFF,&H00FFFFFF,&H50000000,&H50000000,1,0,0,0,100,100,1,0,3,14,0,2,80,80,46,1",
           "Style: Fast,Noto Sans CJK TC,46,&H0000C8FF,&H0000C8FF,&H40000000,&H40000000,1,0,0,0,100,100,1,0,3,12,0,9,60,60,40,1",
           "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    ass += [f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Sub,,0,0,0,,{c}" for a, b, c in cues]
    ass += [f"Dialogue: 1,{ass_time(a)},{ass_time(b)},Fast,,0,0,0,,▶▶ 快轉（AI 思考中）" for a, b in fast_marks]
    (WORK / "subs.ass").write_text("\n".join(ass), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(WORK / "joined.mp4"), "-vf", f"ass={WORK / 'subs.ass'}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "19",
         "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",    # 旁白原本平均 -27.5 dB 太小聲
         "-movflags", "+faststart", str(OUT)])
    print(f"完成：{OUT}（{duration(OUT):.1f} 秒）")


if __name__ == "__main__":
    main()
