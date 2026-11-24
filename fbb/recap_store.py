"""聯盟版的戰報存檔：每產生一篇就存成一個新檔（不覆蓋舊版），網站預設顯示最新版、可以切換舊版。

- 一個「組合」＝週次 × 對戰 × 視角（中立／某隊）× 風格；同一組合可以有好幾個版本（不同時間、模型、署名）。
- 存在 league_recaps/（不上傳 GitHub）。在 Hugging Face 上同時上傳到私人 Dataset 的 league_recaps/，
  Space 重新啟動時會跟著程式一起下載回來，所以大家產生的戰報會一直留著、彼此共用。
- 早期預先產生的 Merrill Madness 視角 25 篇（outputs/season2026/）也當成「Merrill 視角＋體育新聞」的一個版本。
"""
import datetime as dt
import json
import os
import re
import threading
from pathlib import Path

from .constants import SEASON

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "league_recaps"
PRESET = ROOT / "outputs" / f"season{SEASON}"
TW = dt.timezone(dt.timedelta(hours=8))
KEEP = ("version", "facts", "final", "final_program_notes", "calls", "tokens")    # history（每一稿）不存，檔案小很多


def persp_key(perspective):
    """視角："neutral" 或隊伍編號（int）→ 檔名用的 "neutral"／"t5"。"""
    return "neutral" if perspective == "neutral" else f"t{int(perspective)}"


def combo(week, a, b, perspective, style):
    lo, hi = sorted((int(a), int(b)))
    return f"w{int(week):02d}_{lo}v{hi}_{persp_key(perspective)}_{style}"


def clean_nickname(nick):
    """署名會顯示給其他人看：只留文字、數字、空白、連字號，最多 20 字（不讓人塞連結或 Markdown）。"""
    return re.sub(r"[^\w一-鿿 \-]", "", nick or "").strip()[:20]


def versions(week, a, b, perspective, style):
    """這個組合的所有版本（新的在前）：[{"path", "label", "generated_at"}]。"""
    out = []
    for p in sorted(STORE.glob(combo(week, a, b, perspective, style) + "_*.json"), reverse=True):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        label = f"{r.get('generated_at', '?')}｜{r.get('model_label', '?')}" + (f"｜{r['nickname']}" if r.get("nickname") else "")
        out.append({"path": str(p), "label": label, "generated_at": r.get("generated_at", "")})
    if perspective != "neutral" and style == "news":
        preset = PRESET / f"w{int(week):02d}_t{int(perspective)}.json"
        if preset.exists():
            out.append({"path": str(preset), "label": "預先產生（Groq gpt-oss-120b）", "generated_at": ""})
    return out


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(record, week, a, b, perspective, style, model_label, nickname="", upload=True):
    """存成新版本並（在 Hugging Face 上）上傳到私人 Dataset。回傳存好的內容（多了產生時間等欄位）。"""
    STORE.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(TW)
    rec = {k: record[k] for k in KEEP if k in record}
    rec.update(week=int(week), teams=sorted((int(a), int(b))), perspective=perspective, style=style,
               model_label=model_label, nickname=clean_nickname(nickname), generated_at=now.strftime("%Y-%m-%d %H:%M"))
    path = STORE / f"{combo(week, a, b, perspective, style)}_{now:%Y%m%d%H%M%S}.json"
    path.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    if upload:
        upload_async(path)
    return {**rec, "path": str(path)}


def upload_async(path):
    """在背景上傳（約 1～2 秒，不讓使用者等）。只有 Hugging Face 上（有 DATA_REPO、HF_TOKEN）才上傳。"""
    repo, token = os.environ.get("DATA_REPO"), os.environ.get("HF_TOKEN")
    if repo and token:
        threading.Thread(target=_upload, args=(Path(path), repo, token), daemon=True).start()


def _upload(path, repo, token):
    try:
        from huggingface_hub import HfApi
        HfApi(token=token).upload_file(path_or_fileobj=str(path), path_in_repo=f"league_recaps/{path.name}", repo_id=repo,
                                       repo_type="dataset", commit_message=f"新增戰報 {path.stem}")
    except Exception as exc:                       # 上傳失敗不影響這次顯示；只是 Space 重啟後這篇會不見
        print(f"（戰報上傳到 Dataset 失敗：{type(exc).__name__}）")
