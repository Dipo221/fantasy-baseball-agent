"""兩個網站入口（app.py 課程版、app_league.py 聯盟版）共用的小工具：
Agent 每一步的文字、回答下方的說明、把圖存成 PNG、把文字存成可下載的檔案。"""
import json
import tempfile
import uuid
from pathlib import Path

_OUT = Path(tempfile.mkdtemp(prefix="fbb_web_"))       # 下載用的暫存檔（Gradio 會再複製到自己的快取，定期清掉）


def format_step(step):
    req = step["request"]
    if req is None:
        return f"第 {step['step']} 步｜模型輸出格式不對，下一步讓它修正"
    head = f"第 {step['step']} 步｜{req['tool']}　{json.dumps(req['arguments'], ensure_ascii=False)}"
    if req["why"]:
        head += f"\n　理由：{req['why']}"
    if step["kind"] == "plan":
        return f"第 {step['step']} 步｜📋 Planning：先列計畫\n　" + "\n　".join(step["result"]["plan"])
    if step["kind"] == "finish":
        return head + "\n　→ 資料夠了，交給回答階段"
    r = step["result"] or {}
    if step["kind"] == "tool" and r.get("ok") is False:
        return head + f"\n　Python：失敗（{r.get('error', '')}）"
    return head + "\n　Python：完成"


def steps_text(trace):
    return "\n\n".join(format_step(s) for s in trace["steps"])


def footer(trace):
    if trace["status"] != "完成":
        return trace["status"]
    foot = [f"停止原因：{trace['stop_reason']}｜本題用了 {trace.get('tokens', 0):,} tokens",
            "數字核對：" + ("全部數字都查得到來源 ✅" if not trace["unchecked_numbers"] else
                         f"⚠️ 這些數字在工具結果裡找不到，請小心：{'、'.join(trace['unchecked_numbers'])}")]
    return "\n".join(foot)


def _new_path(filename):
    folder = _OUT / uuid.uuid4().hex[:12]                 # 每個檔案一個資料夾：下載時檔名保持乾淨
    folder.mkdir(parents=True)
    return folder / filename


def fig_png(fig, filename="chart.png"):
    """matplotlib 圖 → PNG 路徑（gr.Image 顯示，附下載、全螢幕按鈕）。"""
    if fig is None:
        return None
    from .charts import save_png
    return str(save_png(fig, _new_path(filename)))


def text_file(text, filename):
    """文字 → 可下載的 .md 檔。"""
    path = _new_path(filename)
    path.write_text(text, encoding="utf-8")
    return str(path)
