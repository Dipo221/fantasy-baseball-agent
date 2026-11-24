"""把聯盟版放上 Hugging Face。

- 程式＋聯盟資料 → 私人 Dataset（DATA_REPO）：公開 Space 的檔案任何人都能下載，所以不放在 Space 裡。
- 公開 Space（SPACE）只放 deploy/space/ 的啟動檔，啟動時用 Secrets 裡的 HF_TOKEN 下載私人 Dataset。
- Secrets 從本機的 key 檔讀（不印出）：HF_TOKEN、三把公用額度的 key、網站密碼（.league_password，沒有就到 Space 設定頁自己加）。

用法：
  .venv/bin/python scripts/deploy_space.py          # 只列出要上傳的檔案和要設定的 Secrets（不連網路）
  .venv/bin/python scripts/deploy_space.py --go     # 真的建立／更新、上傳、設定 Secrets
之後改程式再跑一次 --go 就會更新（Dataset 裡這些路徑下已經刪掉的檔案也會跟著刪）。
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER = "Dipo221"
DATA_REPO = f"{USER}/fantasy-baseball-league-data"     # 私人 Dataset
SPACE = f"{USER}/fantasy-baseball-league"              # 公開 Space（網站有 Gradio 密碼）
PRIVATE_FILES = ["app_league.py", "fbb/*.py", "data/season2026/*", "data/glossary/*", "data/statcast_expected_*_2026.csv",
                 "outputs/season2026/w*.json", "outputs/animations/standings_t*.gif"]
SPACE_DIR = ROOT / "deploy" / "space"
SECRETS = {"HF_TOKEN": ROOT / ".hf_key",
           "SHARED_GEMINI_PAID_KEY": ROOT / ".gemini_key",
           "SHARED_GEMINI_FREE_KEY": ROOT / ".gemini_free_key",
           "GROQ_API_KEY": ROOT.parent / "HW08_電路計算小幫手" / ".groq_key",
           "LEAGUE_PASSWORD": ROOT / ".league_password"}
VARIABLES = {"DATA_REPO": DATA_REPO, "SHARED_TOTAL_DAILY": "60"}


def private_files():
    files = sorted({p for pat in PRIVATE_FILES for p in ROOT.glob(pat) if p.is_file()})
    return [p for p in files if "__pycache__" not in p.parts]


def secret_values():
    return {name: path.read_text(encoding="utf-8").strip() for name, path in SECRETS.items()
            if path.exists() and path.read_text(encoding="utf-8").strip()}


def leak_check(files, secrets):
    """要上傳的檔案裡不能有任何一把 key、ESPN cookie。"""
    bad = []
    for p in files + sorted(SPACE_DIR.iterdir()):
        data = p.read_bytes()
        for name, value in secrets.items():
            if value.encode() in data:
                bad.append(f"{p.relative_to(ROOT)} 含有 {name}")
        if re.search(rb"espn_s2=[A-Za-z0-9%+/]{30,}|SWID=\{?[0-9A-Fa-f-]{30,}", data):   # 真的 cookie 值（說明文字裡的「espn_s2=」不算）
            bad.append(f"{p.relative_to(ROOT)} 含有 ESPN cookie")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--go", action="store_true")
    go = ap.parse_args().go

    files, secrets = private_files(), secret_values()
    total = sum(p.stat().st_size for p in files)
    print(f"私人 Dataset {DATA_REPO}：{len(files)} 個檔案、{total / 1e6:.1f} MB")
    for pat in PRIVATE_FILES:
        group = [p for p in files if p.match(pat) or p.relative_to(ROOT).match(pat)]
        print(f"  {pat}：{len(group)} 個，{sum(p.stat().st_size for p in group) / 1e6:.2f} MB")
    print(f"公開 Space {SPACE}：" + "、".join(p.name for p in sorted(SPACE_DIR.iterdir())))
    print("Secrets：" + "、".join(f"{n}{'' if n in secrets else '（沒有檔案，略過）'}" for n in SECRETS))
    print("Variables：" + "、".join(f"{k}={v}" for k, v in VARIABLES.items()))
    bad = leak_check(files, secrets)
    if bad:
        sys.exit("❌ 不上傳：\n" + "\n".join(bad))
    print("檢查：要上傳的檔案裡沒有任何 key 或 ESPN cookie ✅")
    if not go:
        print("\n（只是列出來，沒有上傳。確認後加 --go）")
        return

    from huggingface_hub import HfApi
    api = HfApi(token=secrets["HF_TOKEN"])
    api.create_repo(DATA_REPO, repo_type="dataset", private=True, exist_ok=True)
    if not api.repo_info(DATA_REPO, repo_type="dataset").private:
        sys.exit(f"❌ {DATA_REPO} 不是私人的，停止上傳")
    api.upload_folder(folder_path=ROOT, repo_id=DATA_REPO, repo_type="dataset", allow_patterns=PRIVATE_FILES,
                      ignore_patterns=["**/__pycache__/**"], delete_patterns=PRIVATE_FILES,
                      commit_message="更新程式與資料")
    print(f"✅ 已上傳到私人 Dataset {DATA_REPO}")
    recaps = ROOT / "league_recaps"
    if recaps.exists() and any(recaps.glob("*.json")):
        # 戰報存檔：只新增、不刪除（網站上大家產生的只在 Dataset 裡，本機沒有，不能用 delete_patterns 同步）
        api.upload_folder(folder_path=recaps, path_in_repo="league_recaps", repo_id=DATA_REPO, repo_type="dataset",
                          allow_patterns=["*.json"], commit_message="新增戰報")
        print(f"✅ 戰報存檔已上傳（本機 {len(list(recaps.glob('*.json')))} 篇；Dataset 上原有的都保留）")

    # 硬體選 ZeroGPU：2026-11 起免費帳號建 CPU 的 Gradio Space 會被擋（402，要 PRO）；
    # ZeroGPU 免費帳號（信箱驗證、註冊滿 30 天）可以架 2 個。網站本身不需要 GPU，跑在它的主機上。
    api.create_repo(SPACE, repo_type="space", space_sdk="gradio", space_hardware="zero-a10g", private=False, exist_ok=True)
    for name, value in secrets.items():
        api.add_space_secret(SPACE, name, value)
    for name, value in VARIABLES.items():
        api.add_space_variable(SPACE, name, value)
    before = api.space_info(SPACE).sha
    api.upload_folder(folder_path=SPACE_DIR, repo_id=SPACE, repo_type="space", commit_message="更新啟動檔")
    if api.space_info(SPACE).sha == before:          # 啟動檔沒變就不會重新建置 → 手動重啟，才會重新下載 Dataset 裡的新程式
        api.restart_space(SPACE)
    print(f"✅ Space 已更新：https://huggingface.co/spaces/{SPACE}（建置約需幾分鐘）")
    if "LEAGUE_PASSWORD" not in secrets:
        print("⚠️ 還沒有網站密碼：到 Space 的 Settings → Variables and secrets 新增 LEAGUE_PASSWORD，不然網站不會啟動。")


if __name__ == "__main__":
    main()
