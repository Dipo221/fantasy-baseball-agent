"""讀取 ESPN Fantasy API（非官方）。私人聯盟需要 espn_s2 與 SWID 兩個 cookie，從本機檔案讀，絕不印出。

原始回應會存進 cache_raw/（不上傳），同一個請求第二次直接讀快取，避免重複打 ESPN。
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import httpx

from .constants import LEAGUE_ID, SEASON

PROJ = Path(__file__).resolve().parent.parent
RAW = PROJ / "cache_raw"
GAME = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/flb/seasons/{SEASON}"
LEAGUE = f"{GAME}/segments/0/leagues/{LEAGUE_ID}"


def load_cookies(path=PROJ / ".espn_cookies"):
    cookies = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            cookies[k.strip()] = v.strip().strip('"').strip("'")
    missing = {"espn_s2", "SWID"} - set(cookies)
    if missing:
        sys.exit(f"cookie 檔缺少：{sorted(missing)}（兩行開頭應是 espn_s2= 與 SWID=）")
    return cookies


class Espn:
    def __init__(self, cookies=None, pause=0.6):
        self.cookies = cookies if cookies is not None else load_cookies()
        self.pause = pause
        RAW.mkdir(exist_ok=True)

    def get(self, views, params=None, filt=None, url=LEAGUE, cache_name=None):
        """views：ESPN 的 view 名稱；filt：x-fantasy-filter（dict）。回傳 JSON，並存一份原始檔。"""
        params = [("view", v) for v in views] + sorted((params or {}).items())
        key = json.dumps([url, params, filt], sort_keys=True)
        name = cache_name or "req_" + hashlib.md5(key.encode()).hexdigest()[:12]
        path = RAW / f"{name}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        headers = {"x-fantasy-filter": json.dumps(filt)} if filt else {}
        for attempt in range(4):
            try:
                r = httpx.get(url, params=params, headers=headers, cookies=self.cookies, timeout=60,
                              follow_redirects=True)
                if r.status_code == 200:
                    break
                if r.status_code in (401, 403):
                    sys.exit(f"ESPN 回 {r.status_code}：cookie 可能過期，請重新複製 espn_s2 / SWID")
            except httpx.HTTPError:
                pass
            time.sleep(2 * (attempt + 1))
        else:
            raise RuntimeError(f"ESPN 讀取失敗：{views} {params}")
        data = r.json()
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        time.sleep(self.pause)
        return data
