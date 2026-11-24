"""聯盟公用額度：沒有自己 API key 的人，也能用網站擁有者提供的 key 問軍師、產生戰報。

順序（2026-11-24 使用者決定）：
  1. Gemini 3.8 Flash（綁帳單的 key；品質最好，帳號擁有者在 AI Studio 設每月支出上限）
  2. Gemini 3.5 Flash-Lite（沒綁帳單的免費 key；每分鐘 15 次）
  3. Groq gpt-oss-120b（免費；和課程版共用每天 20 萬 tokens）
前一個失敗（額度用完、忙線、到了支出上限）就自動換下一個（llm.chat 處理）。沒設定的 key 直接跳過。

key 只從環境變數讀（Hugging Face 上放 Space Secrets），不寫檔、不寫 log。
為了不讓額度一下子被用完：每隊每天、全聯盟每天各有上限（台灣時間午夜重置）。
計數放在記憶體：Space 重新啟動會歸零，真正的花費上限靠 AI Studio 的每月支出上限。
"""
import datetime as dt
import os
import threading

from .session import LLMConfig

CHAIN = [("gemini:gemini-3.8-flash", "SHARED_GEMINI_PAID_KEY"),
         ("gemini:gemini-3.5-flash-lite", "SHARED_GEMINI_FREE_KEY"),
         ("groq:openai/gpt-oss-120b", "GROQ_API_KEY")]
PER_TEAM = int(os.environ.get("SHARED_PER_TEAM_DAILY", "10"))       # 每隊每天幾次（問一題 1 次、產生一篇戰報 2 次）
TOTAL = int(os.environ.get("SHARED_TOTAL_DAILY", "60"))             # 全聯盟每天幾次
RECAP_COST = 2                                                       # 戰報約 2 萬 tokens，大約是問一題的 2 倍
TW = dt.timezone(dt.timedelta(hours=8))


def config():
    """公用額度的 LLMConfig（第一個有設定 key 的模型，後面的當備援）；一個都沒設定就回傳 None。"""
    chain = [LLMConfig(model, os.environ[env].strip()) for model, env in CHAIN if os.environ.get(env, "").strip()]
    if not chain:
        return None
    return LLMConfig(chain[0].model, chain[0].api_key, fallbacks=chain[1:])


def available():
    return config() is not None


class Quota:
    """每隊每天、全聯盟每天的次數上限（多人同時用，所以要加鎖）。"""

    def __init__(self, per_team=PER_TEAM, total=TOTAL, today=None):
        self.per_team, self.total = per_team, total
        self._today = today or (lambda: dt.datetime.now(TW).date())
        self._lock = threading.Lock()
        self._day, self._used = None, {}

    def _reset_if_new_day(self):
        if self._day != self._today():
            self._day, self._used = self._today(), {}

    def take(self, team, cost=1):
        """扣次數：(成功與否, 給使用者看的說明)。"""
        with self._lock:
            self._reset_if_new_day()
            mine, everyone = self._used.get(team, 0), sum(self._used.values())
            if mine + cost > self.per_team:
                return False, (f"這隊今天的公用額度用完了（每隊每天 {self.per_team} 次，問一題 1 次、產生戰報 {RECAP_COST} 次），"
                               "明天（台灣時間午夜）再來，或在「🔑 AI 設定」貼上自己的 key 就不受限制。")
            if everyone + cost > self.total:
                return False, (f"全聯盟今天的公用額度用完了（每天 {self.total} 次），明天再來，"
                               "或在「🔑 AI 設定」貼上自己的 key 就不受限制。")
            self._used[team] = mine + cost
            return True, ""

    def refund(self, team, cost=1):
        """失敗（沒有產生回答）就把次數還回去。"""
        with self._lock:
            self._reset_if_new_day()
            self._used[team] = max(0, self._used.get(team, 0) - cost)

    def left(self, team):
        with self._lock:
            self._reset_if_new_day()
            return min(self.per_team - self._used.get(team, 0), self.total - sum(self._used.values()))


QUOTA = Quota()
