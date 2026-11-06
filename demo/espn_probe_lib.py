"""讀取 ESPN 私人聯盟（cookie 從檔案讀，不印出），列出聯盟設定、隊伍與我的對戰結果。"""
import json
import sys
from pathlib import Path

import httpx

PROJ = Path("/home/iclab/AI_class/期末專案_FantasyBaseball")
LEAGUE_ID, SEASON = 1063027670, 2026
BASE = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/flb/seasons/{SEASON}/segments/0/leagues/{LEAGUE_ID}"


def load_cookies():
    cookies = {}
    for line in (PROJ / ".espn_cookies").read_text(encoding="utf-8").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            cookies[k.strip()] = v.strip().strip('"').strip("'")
    missing = {"espn_s2", "SWID"} - set(cookies)
    if missing:
        sys.exit(f"cookie 檔缺少：{sorted(missing)}（請確認兩行開頭是 espn_s2= 與 SWID=）")
    return cookies


def _unused(views, cookies, params=None, headers=None):
    r = httpx.get(BASE, params=[("view", v) for v in views] + list((params or {}).items()),
                  cookies=cookies, headers=headers or {}, timeout=60, follow_redirects=True)
    return r


