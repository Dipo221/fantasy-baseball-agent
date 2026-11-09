"""批次產生全季對戰戰報，存到 outputs/season2026/。

用法：python scripts/run_season.py [起始週 結束週] [--team 2] [--max 8]
- 已經用目前版本（RECAP_VERSION）產生過的週會跳過；程式改版後再跑一次，只會重跑舊版本的週。
- 每篇之間休息，避免撞到 Groq 每分鐘上限；遇到每日額度用完就停下來，明天再跑同一個指令會接著做。
- 每次跑完都會更新 outputs/season2026/README.md 總覽表。
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fbb import llm  # noqa: E402
from fbb.charts import matchup_chart  # noqa: E402
from fbb.constants import MY_TEAM_ID, SEASON  # noqa: E402
from fbb.data import load_season  # noqa: E402
from fbb.recap import RECAP_VERSION, build_facts, program_checks, write_recap  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("weeks", nargs="*", type=int)
ap.add_argument("--team", type=int, default=MY_TEAM_ID)
ap.add_argument("--max", type=int, default=8, help="這次最多產生幾篇（Groq 每天約 20 萬 tokens，一篇約 2 萬）")
ap.add_argument("--pause", type=int, default=30, help="每篇之間休息幾秒")
args = ap.parse_args()

season = load_season()
weeks = range(args.weeks[0], args.weeks[1] + 1) if len(args.weeks) == 2 else sorted(season.weeks)
out = Path(__file__).resolve().parent.parent / "outputs" / f"season{SEASON}"
out.mkdir(parents=True, exist_ok=True)
path = lambda w, ext: out / f"w{w:02d}_t{args.team}.{ext}"


def is_done(w):
    """已產生、而且定稿通過「目前版本」的程式核對，就不用重跑（程式改版不必整批重跑，省額度）。"""
    p = path(w, "json")
    if not p.exists():
        return False
    r = json.loads(p.read_text(encoding="utf-8"))
    return r.get("version") == RECAP_VERSION or not program_checks(r["final"], build_facts(season, w, args.team))


def write_index():
    """總覽表：每週比分、勝負、程式核對結果、用量。核對沒全過的週標出來給人看。"""
    rows, total_tokens = [], 0
    for w in sorted(season.weeks):
        p = path(w, "json")
        if not p.exists():
            rows.append(f"| {w} | | | 尚未產生 | | |")
            continue
        r = json.loads(p.read_text(encoding="utf-8"))
        f, notes = r["facts"], r["final_program_notes"]
        total_tokens += r.get("tokens", 0)
        notes = program_checks(r["final"], build_facts(season, w, args.team))      # 用目前版本的檢查重新核對
        check = "✅ 全部通過" if not notes else f"⚠️ {len(notes)} 條待確認"
        ver = r.get("version", "?") + ("" if is_done(w) else "（不符合目前的檢查，會重跑）")
        rows.append(f"| {w} | {f['stage']} | {f['final_score']['my']:g} : {f['final_score']['opp']:g} {f['opponent']} | "
                    f"{f['final_score']['result']} | {check} | [{p.stem}.md]({p.stem}.md)｜{ver}｜{r.get('tokens', 0):,} tokens |")
    head = (f"# {SEASON} 球季對戰戰報（{season.team_name(args.team)}）\n\n"
            f"由 `scripts/run_season.py` 自動產生；戰報流程版本 {RECAP_VERSION}。累計用量 {total_tokens:,} tokens。\n\n"
            "| 週 | 階段 | 比分（我方 : 對手） | 結果 | 程式核對 | 檔案 |\n|---|---|---|---|---|---|\n")
    (out / "README.md").write_text(head + "\n".join(rows) + "\n", encoding="utf-8")


todo = [w for w in weeks if not is_done(w)]
print(f"要產生 {len(todo)} 週：{todo}（這次最多 {args.max} 篇）", flush=True)
made = 0
for w in todo:
    if made >= args.max:
        print(f"已達這次上限 {args.max} 篇，剩下的下次再跑。")
        break
    if made:
        time.sleep(args.pause)
    print(f"\n=== 第 {w} 週", flush=True)
    try:
        res = write_recap(season, w, args.team, log=lambda m: print("  " + m, flush=True))
    except ValueError as e:                                   # 輪空
        print("  跳過：", e)
        continue
    except RuntimeError as e:
        msg = str(e)
        if "per day" in msg or "TPD" in msg or "RPD" in msg:
            print("  Groq 今天的額度用完了，進度已保存；明天再執行同一個指令會接著做。")
            break
        print("  這週失敗，先跳過：", msg.splitlines()[0][:200])
        continue
    path(w, "json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    path(w, "md").write_text(res["final"], encoding="utf-8")
    matchup_chart(res["facts"], path(w, "png"))
    made += 1
    print(f"  完成：{res['facts']['final_score']['result']}｜程式核對 {'全部通過' if not res['final_program_notes'] else res['final_program_notes']}"
          f"｜{res['calls']} 次呼叫、{res['tokens']:,} tokens", flush=True)
    write_index()

write_index()
print(f"\n這次產生 {made} 篇，共 {llm.USAGE['tokens']:,} tokens。總覽：{out / 'README.md'}")
