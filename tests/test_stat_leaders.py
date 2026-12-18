"""MLB 真實數據排行、整季板凳（11-27 其他模型扮演聯盟成員：OPS、隊伍打擊率、失誤、xERA−ERA、忘記換人都答不出來）。"""
from fbb.bench import bench_report
from fbb.session import Session, use
from fbb.stat_leaders import STATS, _player_totals, stat_leaders
from fbb.statcast import expected_stats


def test_avg_slg_match_statcast():
    """打擊率、長打率由逐場紀錄加總，和 Baseball Savant 一致（246 位規定打席打者）。"""
    tot = _player_totals()
    df = expected_stats(2026, "batter")
    rows = [(r, tot[int(r["player_id"])]) for _, r in df.iterrows() if int(r["player_id"]) in tot]
    assert len(rows) > 200
    for r, t in rows:
        assert abs(STATS["AVG"][2](t) - r["ba"]) <= 0.0015 and abs(STATS["SLG"][2](t) - r["slg"]) <= 0.0015, r["name"]


def test_player_and_team_rankings():
    with use(Session(team=4)):
        ops = stat_leaders("OPS")
        avg = stat_leaders("打擊率", "teams")
        err = stat_leaders("E", "teams")
        era = stat_leaders("ERA")
    assert ops["ranking_lines"][0].startswith("第 1 名 Yordan Alvarez：整體攻擊指數 OPS 1.033")
    assert len(avg["ranking_lines"]) == 12 and "hong" in avg["your_team"] and "全聯盟第 3" in avg["your_team"]
    assert err["ranking_lines"][0].startswith("第 1 名 Yunlin Bear：守備失誤 93")
    assert era["ranking_lines"][0].startswith("第 1 名 Jacob Misiorowski：防禦率 1.80")       # ERA 越低越前面


def test_statcast_and_unavailable():
    assert "Gabriel Hughes" in stat_leaders("ERA-xERA")["ranking_lines"][0]
    imp = stat_leaders("xwOBA", "improvement")
    assert "2025" in imp["ranking_lines"][0] and "→ 2026" in imp["ranking_lines"][0]
    assert not stat_leaders("Barrel%")["ok"] and "沒有" in stat_leaders("Barrel%")["error"]


def test_bench_report():
    with use(Session(team=4)):
        me = bench_report()
        lg = bench_report("all")
    assert "最少的是 15.8%" in me["note"]
    # 12-18：排在後半段寫「第幾少」（以前 Merrill 板凳分數最少寫成「第 12 多」，Groq 讀成偏多）
    assert "全聯盟第 5 少；板凳分數 122.5，全聯盟並列第 5 少" in me["summary"]
    assert me["bench_verdict"].startswith("板凳分數 122.5，比全聯盟平均 235 少")
    mine = bench_report(None)                                   # 沒有 Session → Merrill
    assert "板凳分數 21.5，全聯盟最少" in mine["summary"] and "全聯盟第 5 多" in mine["summary"]
    assert "全聯盟最少" in mine["bench_verdict"] and "差不多" in mine["verdict"]
    assert lg["idle_starts_ranking"][0].startswith("第 1 名 阿倫甲基：先發欄位空轉 377 人次")
    assert lg["bench_points_ranking"][0] == "第 1 名 阿倫甲基：板凳分數 902.5"
    assert "比平均勤快" in me["verdict"]
    with use(Session(team=4)):
        assert "比較常讓沒上場的打者占著先發欄位" in bench_report("阿倫甲基")["verdict"]
        assert "幾乎每天都有調陣容" in bench_report("🚧in TSGH")["verdict"]


def test_default_team_and_unstored_stat_reply():
    """11-27 Groq 把 team 填成 "default"；問 Barrel% 時調度員直接結束，以前回一般的自我介紹。"""
    from fbb.agent import no_tool_reply
    with use(Session(team=4)):
        assert bench_report("default")["team"] == "hong（你）"
        assert no_tool_reply("查一下今年 Barrel% 進步最多的打者是誰").startswith("沒有「barrel」這類數據")
