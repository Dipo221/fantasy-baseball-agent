"""把觸身球（1001）、高飛犧牲打（1002）補進 MLB 逐場紀錄快照（算 OBP、OPS 用；不計分）。
只讀 cache_raw/mlb 的打擊逐場紀錄（不連網路），其他欄位不動。build_mlb_snapshot.py 重建時 mlb._convert 也會帶這兩欄。
用法：python scripts/add_obp_stats.py
"""
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fbb.mlb import CACHE  # noqa: E402

path = ROOT / "data" / "season2026" / "mlb_logs.json.gz"
snap = json.loads(gzip.decompress(path.read_bytes()))
added = missing = 0
for mid, p in snap["players"].items():
    f = CACHE / f"log_{mid}_{snap['season']}_hitting.json"
    if not f.exists():
        missing += not p["pitcher"]
        continue
    extra = {}
    for split in (json.loads(f.read_text(encoding="utf-8")).get("stats") or [{}])[0].get("splits", []):
        st, day = split["stat"], extra.setdefault(split["date"], {})
        for k, name in (("1001", "hitByPitch"), ("1002", "sacFlies")):
            day[k] = day.get(k, 0) + int(st.get(name) or 0)
    for date, st in extra.items():
        st = {k: v for k, v in st.items() if v}
        if st and date in p["logs"]:
            p["logs"][date].update(st)
            added += 1
path.write_bytes(gzip.compress(json.dumps(snap, ensure_ascii=False).encode("utf-8")))
print(f"補了 {added} 個「球員×日期」；打者沒有快取的 {missing} 位")
