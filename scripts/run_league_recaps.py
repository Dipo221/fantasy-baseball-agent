"""聯盟版：批次預先產生戰報（預設：全季 149 場、中立視角、體育新聞），存到 league_recaps/，之後用 deploy_space.py 上傳。

用法：
  .venv/bin/python scripts/run_league_recaps.py --key-file .gemini_key                 # 全部（已經有的組合跳過）
  .venv/bin/python scripts/run_league_recaps.py --key-file .gemini_key --weeks 1-3 --dry-run
選項：--model（預設 gemini:gemini-3.8-flash）、--weeks（例如 1-22 或 5,8）、--style（news／broadcast／roast）、
      --workers（同時寫幾篇，預設 3）、--nickname（預設「預先產生」）、--dry-run（只列出要寫哪些、估花費）。
中斷後再跑一次會從沒寫完的繼續（同一組合已經有任何版本就跳過）。key 檔只讀進記憶體，不印出。
"""
import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fbb import llm, recap_store  # noqa: E402
from fbb.data import load_season  # noqa: E402
from fbb.recap import STYLES, write_recap  # noqa: E402
from fbb.session import LLMConfig, Session, use  # noqa: E402

USD_PER_RECAP = 0.03          # 試寫 4 篇（Gemini 3.8 Flash）約 US$0.023～0.035


def parse_weeks(text, all_weeks):
    if not text:
        return sorted(all_weeks)
    out = set()
    for part in text.split(","):
        a, _, b = part.partition("-")
        out |= set(range(int(a), int(b or a) + 1))
    return sorted(w for w in out if w in all_weeks)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gemini:gemini-3.8-flash")
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--weeks", default="")
    ap.add_argument("--style", default="news", choices=list(STYLES))
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--nickname", default="預先產生")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    season = load_season()
    hf_key = ROOT / ".hf_key"
    if hf_key.exists():               # 先把網站上大家產生的戰報抓下來，已經有的組合就不重寫
        from huggingface_hub import snapshot_download
        snapshot_download(repo_id="Dipo221/fantasy-baseball-league-data", repo_type="dataset", local_dir=ROOT,
                          allow_patterns=["league_recaps/*.json"], token=hf_key.read_text(encoding="utf-8").strip())
    jobs = []
    for w in parse_weeks(a.weeks, season.weeks):
        for m in season.league["schedule"]:
            if m["week"] != w or m["home"] is None or m["away"] is None:
                continue
            if recap_store.versions(w, m["home"], m["away"], "neutral", a.style):
                continue
            jobs.append((w, m["home"], m["away"]))
    print(f"要寫 {len(jobs)} 篇（中立、{STYLES[a.style][0]}），估計約 US${len(jobs) * USD_PER_RECAP:.2f}", flush=True)
    if a.dry_run or not jobs:
        return
    key = Path(a.key_file).read_text(encoding="utf-8").strip()
    label = llm.model_label(a.model)

    def one(job):
        w, home, away = job
        s = Session(llm=LLMConfig(a.model, key))
        t0 = time.time()
        with use(s):
            r = write_recap(season, w, home, log=lambda m: None, neutral=True, style=a.style)
        recap_store.save(r, w, home, away, "neutral", a.style, label, a.nickname, upload=False)
        return job, r["final_program_notes"], s.usage, time.time() - t0

    done, usd, flagged = 0, 0.0, []
    _, p_in, p_out = llm.CANDIDATES.get(a.model, (None, 0, 0))
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        futures = [pool.submit(one, j) for j in jobs]
        for f in as_completed(futures):
            try:
                (w, home, away), notes, usage, secs = f.result()
            except RuntimeError as exc:                  # 額度用完等：停下來，下次再跑會從這裡繼續
                print(f"❌ {str(exc)[:200]}", flush=True)
                for g in futures:
                    g.cancel()
                break
            done += 1
            usd += usage.get("input", 0) / 1e6 * (p_in or 0) + usage.get("output", 0) / 1e6 * (p_out or 0)
            if notes:
                flagged.append((w, home, away, notes))
            print(f"[{done}/{len(jobs)}] 第 {w} 週 {season.team_name(home)} vs {season.team_name(away)}："
                  f"{'程式核對全過' if not notes else '⚠️ ' + notes[0][:60]}｜{secs:.0f} 秒｜累計約 US${usd:.2f}", flush=True)
    print(f"\n完成 {done} 篇，約 US${usd:.2f}；程式核對沒全過的 {len(flagged)} 篇：", flagged[:5])


if __name__ == "__main__":
    main()
