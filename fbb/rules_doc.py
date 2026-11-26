"""把聯盟設定（計分規則、名單欄位）寫成中文文件，給 RAG 用。全部由 Python 從 league.json 產生，數字不會錯。"""
from .constants import SLOTS

NAMES = {  # statId → 中文（2026-11-09 用 MLB 官方紀錄逐筆驗證）
    1: "安打（H）", 5: "全壘打（HR）", 6: "長打（XBH，二壘安打＋三壘安打＋全壘打）", 10: "保送（BB）", 20: "得分（R）",
    21: "打點（RBI）", 23: "盜壘成功（SB）", 24: "盜壘失敗（CS）", 27: "打者被三振（K）", 30: "完全打擊（CYC）",
    72: "打者守備失誤（E；投手的失誤不扣）", 34: "投手每一個出局數（OUTS，一局 = 3 個出局數）", 37: "投手被安打（H）",
    39: "投手保送（BB）", 45: "投手自責分（ER）", 46: "投手被全壘打（HR）", 48: "投手三振（K）", 57: "救援成功（SV）",
    58: "救援失敗（BS）", 60: "中繼成功（HLD）", 62: "完投（CG）", 63: "優質先發（QS：先發至少 6 局、自責分 ≤ 3）",
}


def rules_markdown(season):
    lg = season.league
    sc = sorted(season.scoring.items(), key=lambda kv: (-kv[1], kv[0]))
    bat = [k for k, _ in sc if k < 32 or k == 72]
    pit = [k for k, _ in sc if k not in bat]
    # 11-27：只寫「全壘打（HR）：+3 分」，模型會說「全壘打 +3 分」（一支全壘打其實 +6）→ 這幾項直接附上一支安打實際幾分
    hit_note = {1: f"（每支安打都有這 {season.scoring.get(1, 0):+g}；長打另外再加）",
                6: f"（二壘、三壘安打實際各 {sc_hit(season, 'double'):+g} 分＝安打＋長打）",
                5: f"（只是「全壘打」這一項；一支全壘打實際 {sc_hit(season, 'hr'):+g} 分＝安打＋長打＋全壘打，另外還有得分、打點）"}
    fmt = lambda k: f"- {NAMES.get(k, f'statId {k}')}：{season.scoring[k]:+g} 分{hit_note.get(k, '')}"
    slots = {SLOTS.get(int(k), k): v for k, v in lg["lineup_slot_counts"].items() if v}
    lines = [
        f"# {lg['name']} 聯盟規則（{lg['season']} 球季，ESPN Fantasy Baseball）",
        "",
        f"- 賽制：H2H 積分制（Head-to-Head Points），{lg['size']} 隊。每週和一隊對戰，先發球員一週得分加總，總分高的贏。",
        f"- 例行賽 {lg['regular_season_weeks']} 週，之後 {lg['playoff_team_count']} 隊進季後賽。",
        "- 只有先發欄位的球員得分會計入比分；板凳（BE）與傷兵名單（IL）上的球員得分不算。",
        "- 名單欄位：" + "、".join(f"{k} × {v}" for k, v in slots.items()),
        "",
        "## 打者計分",
        *[fmt(k) for k in bat],
        "",
        "## 投手計分",
        *[fmt(k) for k in pit],
        "",
        "## 計分小提醒",
        f"- 一次安打會同時累加好幾項：一壘安打 = {sc_hit(season, 'single'):+g} 分、二壘安打 = {sc_hit(season, 'double'):+g} 分、"
        f"三壘安打 = {sc_hit(season, 'triple'):+g} 分、全壘打 = {sc_hit(season, 'hr'):+g} 分（全壘打本身還會帶來至少 1 分得分和 1 分打點）。",
        f"- 打者被三振一次 {season.scoring.get(27, 0):+g} 分，比安打的 {season.scoring.get(1, 0):+g} 分影響更大，所以高三振的打者在這個聯盟比較吃虧。",
        f"- 投手每投一局（3 個出局數）得 {3 * season.scoring.get(34, 0):+g} 分；被安打、保送、自責分各扣分，所以「吃局數又少失分」的先發投手最值錢。",
        f"- 救援成功 {season.scoring.get(57, 0):+g}、中繼成功 {season.scoring.get(60, 0):+g}、救援失敗 {season.scoring.get(58, 0):+g}。",
    ]
    return "\n".join(lines)


def sc_hit(season, kind):
    """一支安打實際值幾分：安打（1）＋長打（6）＋全壘打（5），依聯盟設定計算。"""
    g = season.scoring.get
    return g(1, 0) + (g(6, 0) if kind != "single" else 0) + (g(5, 0) if kind == "hr" else 0)
