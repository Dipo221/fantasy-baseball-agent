"""Baseball Savant（Statcast）公開資料：實際 vs 預期數據。不需要登入。

注意：排行榜的 est_woba_minus_woba_diff 欄位，數值其實是「實際 − 預期」，跟名稱相反，
所以這裡一律用原始的 woba 與 est_woba 自己算，不依賴那個欄位。
"""
import io
from pathlib import Path

import httpx
import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
URL = "https://baseballsavant.mlb.com/leaderboard/expected_statistics"


def expected_stats(year, kind="batter", refresh=False):
    """kind：batter / pitcher。回傳 DataFrame，含 luck = 實際 wOBA − 預期 wOBA（正 = 運氣好，負 = 運氣差）。"""
    path = DATA / f"statcast_expected_{kind}_{year}.csv"
    if refresh or not path.exists():
        r = httpx.get(URL, params={"type": kind, "year": year, "position": "", "team": "", "filterType": "bip",
                                   "min": "q", "csv": "true"}, timeout=60, follow_redirects=True)
        r.raise_for_status()
        path.write_bytes(r.content)
    df = pd.read_csv(path, encoding="utf-8-sig")
    df["name"] = df["last_name, first_name"].str.split(", ").str[::-1].str.join(" ")
    df["luck"] = (df["woba"] - df["est_woba"]).round(3)
    return df
