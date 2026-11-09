"""MLB 官方逐場紀錄 → ESPN statId → 聯盟規則算分，要和 ESPN 快照的分數一致。需要網路，連不上就略過。"""
import httpx
import pytest

from fbb.data import load_season
from fbb.mlb import find_player, game_logs
from fbb.scoring import player_points

# 打者、投手、有守備失誤、有雙重賽、名字有 Jr. 的都有
PLAYERS = ["Bobby Witt Jr.", "Ozzie Albies", "Jackson Merrill", "Zack Wheeler", "Louis Varland", "Kyle Stowers"]


def online():
    try:
        httpx.get("https://statsapi.mlb.com/api/v1/sports", timeout=5)
        return True
    except httpx.HTTPError:
        return False


@pytest.mark.skipif(not online(), reason="連不上 MLB Stats API")
def test_mlb_points_match_espn():
    season = load_season()
    by_name = {}
    for d in season.days.values():
        for rows in d["teams"].values():
            for pid, slot, pts, st in rows:
                if st and season.player_name(pid) in PLAYERS:
                    by_name.setdefault(season.player_name(pid), {})[d["date"]] = pts
    total = agree = 0
    for name, days in by_name.items():
        logs = game_logs(find_player(name)["id"], 2026)
        for date, pts in days.items():
            total += 1
            agree += abs(player_points(logs.get(date, {}), season.scoring) - pts) < 0.01
    assert total > 300
    assert agree / total >= 0.99, f"{agree}/{total}"          # 容許極少數 MLB 賽後更正成績


@pytest.mark.skipif(not online(), reason="連不上 MLB Stats API")
def test_pitcher_errors_not_counted():
    """ESPN 不扣投手的守備失誤：Louis Varland 2026-05-20 有一次失誤，但 ESPN 給 7 分。"""
    logs = game_logs(find_player("Louis Varland")["id"], 2026)
    assert 72 not in logs["2026-05-20"]
    assert player_points(logs["2026-05-20"], load_season().scoring) == 7.0
