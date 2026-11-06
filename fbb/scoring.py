"""依聯盟計分規則算 Fantasy 分數。全部由 Python 計算，LLM 不碰數字。"""
from .constants import BENCH_SLOTS


def player_points(stats, scoring):
    """stats：{statId: 數量}；scoring：{statId: 每單位幾分}。"""
    return round(sum(scoring.get(int(k), 0) * v for k, v in stats.items()), 2)


def team_day_points(season, sp, tid, recompute=True):
    """某隊某天先發球員的得分合計（板凳、傷兵不算）。"""
    total = 0.0
    for r in season.roster(sp, tid):
        if r["starter"]:
            total += player_points(r["stats"], season.scoring) if recompute else r["points"]
    return round(total, 2)


def team_week_points(season, week, tid, recompute=True):
    return round(sum(team_day_points(season, sp, tid, recompute) for sp in season.weeks[week]["scoring_periods"]
                     if sp in season.days), 2)


def explain(stats, scoring, names):
    """把一位球員一天的得分拆成每一項：[(項目, 數量, 每單位分數, 小計)]，給使用者核對用。"""
    rows = []
    for k, v in sorted(stats.items()):
        k = int(k)
        if scoring.get(k):
            rows.append((names.get(k, str(k)), v, scoring[k], round(v * scoring[k], 2)))
    return rows
