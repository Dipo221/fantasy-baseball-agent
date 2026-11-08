"""產生一篇對戰戰報：python scripts/run_recap.py <週> [隊伍 id，預設 2]，結果存到 outputs/。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fbb.charts import matchup_chart  # noqa: E402
from fbb.constants import MY_TEAM_ID  # noqa: E402
from fbb.data import load_season  # noqa: E402
from fbb.recap import write_recap  # noqa: E402

week = int(sys.argv[1])
tid = int(sys.argv[2]) if len(sys.argv) > 2 else MY_TEAM_ID
out = Path(__file__).resolve().parent.parent / "outputs"
out.mkdir(exist_ok=True)
season = load_season()
res = write_recap(season, week, tid)
stem = f"recap_w{week}_t{tid}"
(out / f"{stem}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
(out / f"{stem}.md").write_text(res["final"], encoding="utf-8")
matchup_chart(res["facts"], out / f"{stem}.png")
print(res["final"])
print("\n定稿程式核對：", res["final_program_notes"] or "全部通過", "｜LLM 呼叫", res["calls"], "次、tokens", res["tokens"])
