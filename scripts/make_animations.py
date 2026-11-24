"""預先產生 12 隊的排名變化動畫（outputs/animations/standings_t{隊}.gif）。

上線前跑一次：網站上第一次產生一隊要約 30 秒、而且會佔住畫圖的鎖（別人的圖要等），所以先做好放進私人 Dataset。
已經有的檔案會跳過；要重做就先刪掉。
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fbb.charts import standings_animation  # noqa: E402
from fbb.data import load_season  # noqa: E402

out = ROOT / "outputs" / "animations"
out.mkdir(parents=True, exist_ok=True)
for t in sorted(load_season().teams):
    path = out / f"standings_t{t}.gif"
    if path.exists():
        print(f"第 {t} 隊：已經有了，跳過", flush=True)
        continue
    t0 = time.time()
    standings_animation(t, str(path))
    print(f"第 {t} 隊：{time.time() - t0:.0f} 秒、{path.stat().st_size / 1e6:.1f} MB", flush=True)
