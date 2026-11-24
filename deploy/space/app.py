"""公開 Space 的啟動檔。

Space 設成公開（聯盟成員不用註冊 Hugging Face 帳號），但公開 Space 裡的檔案任何人都能下載，
所以程式和聯盟資料都放在私人 Dataset（DATA_REPO），啟動時用 Space Secrets 裡的 HF_TOKEN 下載到 private/，
再執行裡面的 app_league.py（網站本身還有一層 Gradio 密碼）。
"""
import os
import runpy
import sys
from pathlib import Path

try:
    import spaces  # noqa: F401  ZeroGPU：要在 torch 之前 import（平台會自動安裝這個套件）
except ImportError:
    pass
from huggingface_hub import snapshot_download

target = Path(__file__).resolve().parent / "private"
snapshot_download(repo_id=os.environ["DATA_REPO"], repo_type="dataset", token=os.environ["HF_TOKEN"], local_dir=target)
sys.path.insert(0, str(target))
os.chdir(target)
runpy.run_path(str(target / "app_league.py"), run_name="__main__")
