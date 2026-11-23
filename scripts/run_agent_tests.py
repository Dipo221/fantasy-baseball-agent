"""用真的 Groq 跑一輪 ① 球員分析 Agent 的測試題，結果存到 outputs/agent_tests/<輪次>.json 給人工檢查。

用法：python scripts/run_agent_tests.py round1 [題號 ...]
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fbb.agent import run_agent  # noqa: E402

from agent_testset import TESTS  # noqa: E402

name = sys.argv[1] if len(sys.argv) > 1 else "round1"
picks = [int(x) for x in sys.argv[2:]] or list(range(1, len(TESTS) + 1))
out = Path(__file__).resolve().parent.parent / "outputs" / "agent_tests"
out.mkdir(parents=True, exist_ok=True)
path = out / f"{name}.json"
results = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
for i in picks:
    kind, q, _ = TESTS[i - 1]
    print(f"\n===== 第 {i} 題（{kind}）{q}", flush=True)
    t = run_agent(q)
    steps = [{"tool": s["request"]["tool"] if s["request"] else None, "arguments": s["request"]["arguments"] if s["request"] else None,
              "kind": s["kind"], "ok": (s["result"] or {}).get("ok"),
              **({"raw": s["raw"][:300], "error": (s["result"] or {}).get("error")} if s["kind"] == "error" else {})} for s in t["steps"]]
    for s in steps:
        print("  步驟：", s, flush=True)
    print("  回答：\n" + t["answer"], flush=True)
    print(f"  停止原因：{t['stop_reason']}｜數字核對：{t['unchecked_numbers'] or '全部查得到'}｜{t.get('tokens', 0):,} tokens｜{t['status'][:80]}",
          flush=True)
    results[str(i)] = {"kind": kind, "question": q, "steps": steps, "answer": t["answer"], "stop_reason": t["stop_reason"],
                       "unchecked_numbers": t["unchecked_numbers"], "tokens": t.get("tokens", 0), "status": t["status"]}
    path.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    time.sleep(10)
