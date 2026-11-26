"""聯盟公用額度：沒有自己 API key 的人，也能用網站擁有者提供的 key 問軍師、產生戰報。

順序（2026-11-24 使用者決定；11-26 改成 Groq 第二、Flash-Lite 第三）：
  1. Gemini 3.8 Flash（綁帳單的 key；品質最好，帳號擁有者在 AI Studio 設每月支出上限）
  2. Groq gpt-oss-120b（免費；和課程版共用每天 20 萬 tokens）
  3. Gemini 3.5 Flash-Lite（沒綁帳單的免費 key；每分鐘 15 次）
前一個失敗（額度用完、忙線、到了支出上限）就自動換下一個（llm.chat 處理）。沒設定的 key 直接跳過。

key 只從環境變數讀（Hugging Face 上放 Space Secrets），不寫檔、不寫 log。
為了不讓額度一下子被用完：全聯盟每天有次數上限（台灣時間午夜重置）。使用者決定（11-24）不限制每隊。
計數放在記憶體：Space 重新啟動會歸零，真正的花費上限靠 AI Studio 的每月支出上限。
"""
import datetime as dt
import os
import re
import threading
import time

from .session import LLMConfig

CHAIN = [("gemini:gemini-3.8-flash", "SHARED_GEMINI_PAID_KEY"),
         ("groq:openai/gpt-oss-120b", "GROQ_API_KEY"),
         ("gemini:gemini-3.5-flash-lite", "SHARED_GEMINI_FREE_KEY")]
TOTAL = int(os.environ.get("SHARED_TOTAL_DAILY", "60"))             # 全聯盟每天幾次（問一題 1 次、產生一篇戰報 2 次）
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
    """全聯盟每天的次數上限（多人同時用，所以要加鎖）。"""

    def __init__(self, total=TOTAL, today=None):
        self.total = total
        self._today = today or (lambda: dt.datetime.now(TW).date())
        self._lock = threading.Lock()
        self._day, self._used = None, 0

    def _reset_if_new_day(self):
        if self._day != self._today():
            self._day, self._used = self._today(), 0

    def take(self, cost=1):
        """扣次數：(成功與否, 給使用者看的說明)。"""
        with self._lock:
            self._reset_if_new_day()
            if self._used + cost > self.total:
                return False, (f"全聯盟今天的公用額度用完了（每天 {self.total} 次，問一題 1 次、產生戰報 {RECAP_COST} 次），"
                               "明天（台灣時間午夜）再來，或在「🔑 AI 設定」貼上自己的 key 就不受限制。")
            self._used += cost
            return True, ""

    def refund(self, cost=1):
        """失敗（沒有產生回答）就把次數還回去。"""
        with self._lock:
            self._reset_if_new_day()
            self._used = max(0, self._used - cost)

    def left(self):
        with self._lock:
            self._reset_if_new_day()
            return self.total - self._used


QUOTA = Quota()


# ---------- Groq 剩多少（11-26 使用者要求給大家看；可以接受「約」） ----------
GROQ_DAILY = 200_000            # gpt-oss-120b 免費方案每天 tokens（真正的上限以錯誤訊息裡的 Limit 為準）
TOKENS_PER_QUESTION = 10_000    # 問一題約 3,500～10,000 tokens（取保守的）
TOKENS_PER_RECAP = 20_000       # 一篇戰報約 1.6～2.5 萬


class GroqMeter:
    """估計公用 Groq key 用掉多少每日額度。

    Groq 不提供「今天還剩多少 tokens」（回應標頭只有每天次數、每分鐘 tokens；11-26 實測確認），
    只有用完時的錯誤訊息會寫「Limit 200000, Used 199500 … try again in 7m12s」。
    Groq 的每日額度是邊用邊回補（差 1,000 tokens 要等約 7 分鐘 ≈ 每秒回補 上限÷86,400），
    所以用「水桶」估：網站每次用 Groq 就加進去、隨時間漏掉；碰到用完的錯誤就照訊息裡的真實用量校正。
    看不到的：同一把 key 在別的地方（課程版、本機測試）用掉的量；Space 重新啟動會歸零 → 顯示「約」。
    """

    def __init__(self, limit=GROQ_DAILY, now=time.time):
        self.limit = limit
        self._now = now
        self._lock = threading.Lock()
        self._used, self._t = 0.0, now()

    def _drain(self):
        t = self._now()
        self._used = max(0.0, self._used - self.limit / 86_400 * (t - self._t))
        self._t = t

    def add(self, tokens):
        with self._lock:
            self._drain()
            self._used += tokens

    def observe_error(self, text):
        """Groq 每日額度用完的錯誤訊息 → 用裡面的真實上限和用量校正。"""
        m = re.search(r"tokens per day \(TPD\): Limit (\d+), Used (\d+)", text or "")
        if m:
            with self._lock:
                self._drain()
                self.limit, self._used = int(m.group(1)), float(m.group(2))

    def left(self):
        with self._lock:
            self._drain()
            return max(0, int(self.limit - self._used))

    def status(self):
        """給大家看的一行說明。"""
        left = self.left()
        if left < TOKENS_PER_QUESTION:
            mins = (TOKENS_PER_QUESTION - left) / (self.limit / 86_400) / 60
            when = f"約 {mins:.0f} 分鐘" if mins < 90 else f"約 {mins / 60:.1f} 小時"
            return f"Groq 暫時用完，{when}後回補到夠問一題"
        return f"Groq 約剩 {left / 10_000:.1f} 萬 tokens（約 {left // TOKENS_PER_QUESTION} 題／{left // TOKENS_PER_RECAP} 篇戰報）"


GROQ = GroqMeter()


def is_shared_groq(provider, key):
    """這次呼叫用的是不是公用的 Groq key（使用者自己貼的 Groq key 不算）。key=None 是課程版／本機的預設 key。"""
    return provider == "groq" and (key is None or key == os.environ.get("GROQ_API_KEY", "").strip())


def status_line():
    """網站上顯示的公用額度狀態（沒有公用額度就空白）。"""
    if not available():
        return ""
    parts = [f"全聯盟今天還剩 {QUOTA.left()} 次"]
    if os.environ.get("GROQ_API_KEY", "").strip():
        parts.append(GROQ.status())
    return "<small>📊 公用額度：" + "｜".join(parts) + "</small>"
