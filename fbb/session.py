"""一次請求的狀態：我是哪一隊、這一題畫的圖、用了多少 tokens、用哪個模型和誰的 API key。

為什麼需要：放上網站後會有好幾個人同時用。以前這些東西是全伺服器共用的變數（CHARTS、USAGE、GROQ_API_KEY 環境變數），
A 輸入的 key 會被 B 拿去用、兩個人同時問會看到對方的圖。現在每次請求各自一份 Session，用 contextvars 綁在
「正在處理這個請求的那條執行緒」上，程式裡任何地方用 current() 拿到的都是自己的。

注意：Gradio 的產生器（一步一步 yield 的函式）每次繼續執行都可能換一條執行緒、拿到新的 context，
所以產生器在每次 yield 之後要重新 bind()（agent.run_agent_iter 有這樣做）。
"""
import contextvars
from contextlib import contextmanager
from dataclasses import dataclass, field

from .constants import MY_TEAM_ID


@dataclass
class LLMConfig:
    """用哪個模型、誰的 key。api_key 只存在這個物件裡（不寫檔、不寫 log、不放環境變數）。"""
    model: str                      # AISuite 格式，例如 "groq:openai/gpt-oss-120b"
    api_key: str = field(repr=False, default="")
    fallbacks: list = field(repr=False, default_factory=list)    # 公用額度：這個失敗（額度用完、忙線…）就依序換下一個 LLMConfig

    @property
    def provider(self):
        return self.model.split(":", 1)[0]


@dataclass
class Session:
    team: int = MY_TEAM_ID                                       # 「我」是哪一隊
    llm: LLMConfig | None = None                                 # None → 用環境變數／Colab Secrets 的 Groq key（課程版、本機）
    retrospective: bool = False                                  # 回顧模式（聯盟版）：球季已結束，沒用回測工具的題目不給操作建議
    charts: list = field(default_factory=list)                   # 這一題畫出來的圖
    chart_players: dict = field(default_factory=dict)            # 這一題畫過圖的球員（畫第二位時合成比較圖）
    usage: dict = field(default_factory=lambda: {"calls": 0, "tokens": 0})


_DEFAULT = Session()                                             # 沒有綁定時（命令列、測試、notebook）用這個
_current = contextvars.ContextVar("fbb_session", default=None)


def current():
    return _current.get() or _DEFAULT


def bind(session):
    """把 session 綁到目前的 context（產生器每次 yield 之後要再呼叫一次）。傳 None 表示解除綁定。"""
    _current.set(session)
    return session


def bound():
    """目前綁定的 session（沒有綁定是 None；跟 current() 不同，不會退回預設值）。"""
    return _current.get()


@contextmanager
def use(session):
    """with use(Session(team=5, llm=...)): 這段程式碼裡的 current() 都是這個 session。"""
    token = _current.set(session)
    try:
        yield session
    finally:
        _current.reset(token)


def my_team():
    return current().team
