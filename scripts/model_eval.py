"""用指定的模型跑一輪測試：22 題 Agent 測試題＋幾篇戰報，記錄選工具對不對、程式核對抓到幾個問題、tokens 與估計花費。

用法：
  python scripts/model_eval.py gemini:gemini-3.8-flash .gemini_key
  python scripts/model_eval.py anthropic:claude-opus-5-5 .anthropic_key --questions 1,5,17 --recaps 16
  python scripts/model_eval.py groq:openai/gpt-oss-120b ../HW08_電路計算小幫手/.groq_key --name groq_baseline
選項：--questions 題號（預設全部）、--recaps 週次（預設 16,23；給 0 表示不跑）、--name 結果檔名、--course（課程版模式，預設聯盟版回顧模式）。

key 檔只有一行 key：程式只讀進記憶體交給 Session，不印出、不寫進結果檔。
結果存到 outputs/model_tests/<名稱>.json；中斷後再跑同一個名稱，已完成的題目會跳過。
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fbb import llm  # noqa: E402
from fbb.agent import run_agent  # noqa: E402
from fbb.data import load_season  # noqa: E402
from fbb.session import LLMConfig, Session, use  # noqa: E402

from agent_testset import TESTS, route_ok  # noqa: E402

USD_TO_TWD = 32          # 粗估用，實際以帳單為準


def cost(model, inp, out):
    _, p_in, p_out = llm.CANDIDATES.get(model, (None, None, None))
    if p_in is None:
        return None
    return round(inp / 1e6 * p_in + out / 1e6 * p_out, 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("key_file")
    ap.add_argument("--questions", default="")
    ap.add_argument("--recaps", default="16,23")
    ap.add_argument("--name", default="")
    ap.add_argument("--course", action="store_true")
    a = ap.parse_args()

    key = Path(a.key_file).read_text(encoding="utf-8").strip()
    if not key:
        sys.exit(f"{a.key_file} 是空的")
    name = a.name or a.model.replace(":", "_").replace("/", "_")
    out_dir = ROOT / "outputs" / "model_tests"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.json"
    res = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"model": a.model, "questions": {}, "recaps": {}}
    session = lambda: Session(team=2, llm=LLMConfig(a.model, key), retrospective=not a.course)
    save = lambda: path.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

    picks = [int(x) for x in a.questions.split(",") if x] or list(range(1, len(TESTS) + 1))
    for i in picks:
        if str(i) in res["questions"] and res["questions"][str(i)]["status"] == "完成":
            continue
        kind, q, expected = TESTS[i - 1]
        print(f"\n===== 第 {i} 題（{kind}）{q}", flush=True)
        t0 = time.time()
        t = run_agent(q, session=session())
        refl = t.get("reflection", {})
        u = t.get("usage", {})
        row = {"kind": kind, "question": q, "status": t["status"], "seconds": round(time.time() - t0, 1),
               "tools": [s["request"]["tool"] if s["request"] else f"（{s['kind']}）" for s in t["steps"]],
               "route_ok": route_ok(t["steps"], expected), "answer": t["answer"],
               "first_draft_problems": refl.get("program_notes", []), "after_revision": refl.get("after_revision", []),
               "removed_sentences": refl.get("removed", []) + refl.get("dropped_advice", []),
               "unchecked_numbers": t["unchecked_numbers"], "input": u.get("input", 0), "output": u.get("output", 0),
               "usd": cost(a.model, u.get("input", 0), u.get("output", 0))}
        res["questions"][str(i)] = row
        save()
        print(f"  工具：{row['tools']}｜選對工具：{'✅' if row['route_ok'] else '❌'}｜初稿問題 {len(row['first_draft_problems'])}"
              f"｜刪句 {len(row['removed_sentences'])}｜{row['input'] + row['output']:,} tokens｜{row['seconds']}s｜{t['status'][:60]}",
              flush=True)
        print("  回答：\n" + (t["answer"] or "")[:1200], flush=True)

    weeks = [int(x) for x in a.recaps.split(",") if x and x != "0"]
    if weeks:
        from fbb.recap import write_recap
        season = load_season()
        for w in weeks:
            if str(w) in res["recaps"] and res["recaps"][str(w)].get("final"):
                continue
            print(f"\n===== 戰報第 {w} 週", flush=True)
            s = session()
            t0 = time.time()
            try:
                with use(s):
                    r = write_recap(season, w, 2, log=lambda m: None)
                row = {"final": r["final"], "final_program_notes": r["final_program_notes"], "calls": r["calls"],
                       "input": s.usage.get("input", 0), "output": s.usage.get("output", 0)}
            except RuntimeError as exc:
                row = {"final": "", "error": str(exc)[:500], "input": s.usage.get("input", 0), "output": s.usage.get("output", 0)}
            row.update(seconds=round(time.time() - t0, 1), usd=cost(a.model, row["input"], row["output"]))
            res["recaps"][str(w)] = row
            save()
            print(f"  程式核對：{row.get('final_program_notes', row.get('error'))}｜{row['input'] + row['output']:,} tokens｜{row['seconds']}s",
                  flush=True)
            print((row["final"] or "")[:1500], flush=True)

    qs = list(res["questions"].values())
    rs = list(res["recaps"].values())
    tok = sum(x["input"] + x["output"] for x in qs + rs)
    usd = [x["usd"] for x in qs + rs if x.get("usd") is not None]
    summary = {
        "題數": len(qs), "完成": sum(x["status"] == "完成" for x in qs), "選對工具": sum(x["route_ok"] for x in qs),
        "初稿被程式抓到問題的題數": sum(bool(x["first_draft_problems"]) for x in qs),
        "修改後還有問題的題數": sum(bool(x["after_revision"]) for x in qs),
        "被程式刪掉的句子": sum(len(x["removed_sentences"]) for x in qs),
        "數字查不到來源的題數": sum(bool(x["unchecked_numbers"]) for x in qs),
        "戰報篇數": len(rs), "戰報程式核對全過": sum(not x.get("final_program_notes") and bool(x.get("final")) for x in rs),
        "總 tokens": tok, "平均每題 tokens": round(sum(x["input"] + x["output"] for x in qs) / max(len(qs), 1)),
        "平均每題秒數": round(sum(x["seconds"] for x in qs) / max(len(qs), 1), 1),
        "估計花費（美元）": round(sum(usd), 3) if usd else "免費額度",
        "估計花費（台幣，約）": round(sum(usd) * USD_TO_TWD, 1) if usd else "免費額度",
    }
    res["summary"] = summary
    save()
    print("\n===== 總結：" + json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"結果：{path}")


if __name__ == "__main__":
    main()
