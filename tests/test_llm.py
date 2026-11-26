"""多家模型的呼叫層（不連網路：用模擬的錯誤物件和假的呼叫函式）。"""
import pytest

from fbb import llm
from fbb.session import LLMConfig, Session, use


class FakeError(Exception):
    def __init__(self, msg, status_code=None, code=None):
        super().__init__(msg)
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code


def test_status_from_each_sdk_shape():
    assert llm._status(FakeError("x", status_code=401)) == 401            # openai／anthropic
    assert llm._status(FakeError("x", code=429)) == 429                   # google-genai ClientError
    assert llm._status(FakeError("Error code: 404 - not found")) == 404   # 只在訊息裡（AISuite 包過的）
    assert llm._status(FakeError("沒有狀態碼")) is None


def test_rate_limit_wait_gemini_and_groq():
    assert llm.rate_limit_wait(FakeError("429 RESOURCE_EXHAUSTED. Please retry in 23.4s.", code=429)) == 23.4
    assert llm.rate_limit_wait(FakeError("Rate limit. Please try again in 1m2.5s", status_code=429)) == 62.5
    assert llm.rate_limit_wait(FakeError("bad request", status_code=400)) is None


def test_no_retry_when_waiting_wont_help(monkeypatch):
    """OpenAI 沒餘額也是 429：以前會當成每分鐘限制、重試等了 134 秒才放棄（2026-11-24 實測）。Gemini 每日額度同理。"""
    no_credit = FakeError("Error code: 429 - You have no credits remaining. Add credits ... /billing/", status_code=429)
    gemini_day = FakeError("429 RESOURCE_EXHAUSTED. quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier. Please retry in 40s.", code=429)
    assert llm.rate_limit_wait(no_credit) is None and llm.rate_limit_wait(gemini_day) is None
    assert llm.rate_limit_wait(FakeError("Limit 200000, Used 199000 tokens per day (TPD). Please try again in 30s", status_code=429)) == 30
    assert "付款" in llm.friendly_error(no_credit, "openai")
    assert "今天的額度用完" in llm.friendly_error(gemini_day, "gemini")
    calls = []

    def broke(*a):
        calls.append(1)
        raise no_credit
    monkeypatch.setitem(llm.CALLERS, "openai", broke)
    monkeypatch.setattr(llm.time, "sleep", lambda s: pytest.fail("不該等待重試"))
    with use(Session(llm=LLMConfig("openai:gpt-6-luna", "sk-test"))):
        with pytest.raises(RuntimeError, match="付款"):
            llm.chat("s", "u")
    assert len(calls) == 1


def test_gemini_per_minute_limit_is_waited_not_billing():
    """2026-11-24 免費 key 實測：每分鐘限制的訊息也寫「exceeded your current quota… billing details」，
    之前被當成沒餘額、不重試，Flash-Lite 測試 22 題失敗 10 題。"""
    per_min = FakeError(
        "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota, please check your plan "
        "and billing details. \\n* Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, "
        "limit: 15, model: gemini-3.5-flash-lite, description: Generate content requests per minute limit exceeded on Free Tier. "
        "See https://aistudio.google.com/docs/rate-limits.\\nPlease retry in 23.14471955s.'", code=429)
    assert llm.rate_limit_wait(per_min) == 23.14471955
    msg = llm.friendly_error(per_min, "gemini")
    assert "每分鐘最多呼叫 15 次" in msg and "付款" not in msg
    per_day = FakeError(str(per_min).replace("per minute", "per day"), code=429)
    assert llm.rate_limit_wait(per_day) is None and "今天的額度用完" in llm.friendly_error(per_day, "gemini")


def test_overloaded_server_is_retried(monkeypatch):
    """2026-11-24 實測：免費 key 第一次呼叫就碰到 Gemini 503「high demand」→ 以前直接失敗，現在等一下重試。"""
    busy = FakeError("503 UNAVAILABLE. This model is currently experiencing high demand.", code=503)
    assert llm.is_overloaded(busy) and llm.is_overloaded(FakeError("overloaded_error", status_code=529))
    assert not llm.is_overloaded(FakeError("bad request", status_code=400))
    assert "太忙" in llm.friendly_error(busy, "gemini")
    replies = iter([busy, busy, ("好", 10, 5)])

    def flaky(*a):
        r = next(replies)
        if isinstance(r, Exception):
            raise r
        return r
    waits = []
    monkeypatch.setitem(llm.CALLERS, "gemini", flaky)
    monkeypatch.setattr(llm.time, "sleep", waits.append)
    with use(Session(llm=LLMConfig("gemini:gemini-3.8-flash", "k"))):
        assert llm.chat("s", "u") == "好"
    assert waits == [5, 10]


def test_friendly_errors():
    assert "找不到這個模型" in llm.friendly_error(FakeError("model not found", status_code=404), "openai")
    assert "API key 不對" in llm.friendly_error(FakeError("400 API key not valid", code=400), "gemini")
    assert "用量到上限" in llm.friendly_error(FakeError("quota", code=429), "gemini")
    assert "付款" in llm.friendly_error(FakeError("Your credit balance is too low", status_code=400), "anthropic")


def test_depth_from_temperature():
    assert llm._depth(0.0) == "low" and llm._depth(0.3) == "medium" and llm._depth(0.7) == "medium"


def test_chat_routes_by_prefix_and_counts_usage(monkeypatch):
    seen = {}

    def fake_gemini(name, key, system, user, temperature, max_tokens):
        seen.update(name=name, key=key)
        return "好", 100, 40
    monkeypatch.setitem(llm.CALLERS, "gemini", fake_gemini)
    s = Session(llm=LLMConfig("gemini:gemini-3.8-flash", "AIza-test"))
    with use(s):
        assert llm.chat("s", "u") == "好"
    assert seen == {"name": "gemini-3.8-flash", "key": "AIza-test"}
    assert s.usage["input"] == 100 and s.usage["output"] == 40 and s.usage["tokens"] == 140


def test_refusal_is_not_retried(monkeypatch):
    calls = []

    def refuse(*a):
        calls.append(1)
        raise RuntimeError("Claude 這次拒絕回答")
    monkeypatch.setitem(llm.CALLERS, "anthropic", refuse)
    with use(Session(llm=LLMConfig("anthropic:claude-opus-5-5", "sk-ant-test"))):
        with pytest.raises(RuntimeError, match="拒絕"):
            llm.chat("s", "u")
    assert len(calls) == 1


def test_bad_model_strings():
    for model, msg in (("gpt-6.2-sol", "前綴"), ("mistral:large", "不支援")):
        with use(Session(llm=LLMConfig(model, "k"))):
            with pytest.raises(RuntimeError, match=msg):
                llm.chat("s", "u")


def test_quota_total_refund_and_new_day():
    from fbb.shared import Quota
    day = {"d": 1}
    q = Quota(total=4, today=lambda: day["d"])
    assert q.take(2)[0] and q.take(1)[0]
    ok, msg = q.take(2)
    assert not ok and "全聯盟" in msg                                          # 全聯盟 4 次：已用 3
    q.refund(1)
    assert q.left() == 2 and q.take(2)[0] and q.left() == 0
    day["d"] = 2                                                               # 隔天歸零
    assert q.left() == 4


def test_shared_config_skips_missing_keys(monkeypatch):
    from fbb import shared
    for _, env in shared.CHAIN:
        monkeypatch.delenv(env, raising=False)
    assert shared.config() is None
    monkeypatch.setenv("SHARED_GEMINI_FREE_KEY", " free ")
    monkeypatch.setenv("GROQ_API_KEY", "groq")
    cfg = shared.config()                                                      # 沒有 3.8 Flash → Groq 第一、Flash-Lite 備援
    assert cfg.model == "groq:openai/gpt-oss-120b" and cfg.api_key == "groq"
    assert [f.model for f in cfg.fallbacks] == ["gemini:gemini-3.5-flash-lite"] and cfg.fallbacks[0].api_key == "free"
    monkeypatch.setenv("SHARED_GEMINI_PAID_KEY", "paid")
    assert [shared.config().model] + [f.model for f in shared.config().fallbacks] == [
        "gemini:gemini-3.8-flash", "groq:openai/gpt-oss-120b", "gemini:gemini-3.5-flash-lite"]   # 11-26：Groq 第二、Flash-Lite 第三
    assert "free" not in repr(cfg) and "groq" not in repr(cfg).replace("groq:", "")            # key 不會出現在 log


def test_fallback_not_used_for_own_key_errors(monkeypatch):
    """自己的 key（沒有備援）失敗就直接報錯，不會偷偷改用別的模型。"""
    monkeypatch.setitem(llm.CALLERS, "gemini", lambda *a: (_ for _ in ()).throw(FakeError("API key not valid", code=400)))
    with use(Session(llm=LLMConfig("gemini:gemini-3.8-flash", "bad"))):
        with pytest.raises(RuntimeError, match="API key 不對"):
            llm.chat("s", "u")


def test_groq_meter_drains_and_calibrates():
    """11-26：Groq 不提供每天還剩多少 → 網站自己估（水桶：用掉的加進去、每秒回補 上限÷86,400），碰到用完的錯誤就校正。"""
    from fbb import shared
    t = {"now": 0.0}
    m = shared.GroqMeter(limit=200_000, now=lambda: t["now"])
    assert m.left() == 200_000 and m.status() == "Groq 約剩 20.0 萬 tokens（約 20 題／10 篇戰報）"
    m.add(50_000)
    assert m.left() == 150_000
    t["now"] = 43_200                                                          # 半天後回補 10 萬
    assert m.left() == 200_000
    m.observe_error("Rate limit reached for model `openai/gpt-oss-120b` in organization `org_x` service tier `on_demand` "
                    "on tokens per day (TPD): Limit 200000, Used 199500, Requested 6000. Please try again in 39m.")
    assert m.left() == 500 and m.status() == "Groq 暫時用完，約 68 分鐘後回補到夠問一題"
    m.observe_error("tokens per minute (TPM): Limit 8000, Used 7900")         # 每分鐘的限制不影響每日估計
    assert m.left() == 500


def test_groq_meter_counts_only_shared_key(monkeypatch):
    from fbb import shared
    monkeypatch.setenv("GROQ_API_KEY", "shared-groq")
    monkeypatch.setattr(shared, "GROQ", shared.GroqMeter())
    monkeypatch.setitem(llm.CALLERS, "groq", lambda *a: ("好", 700, 300))
    with use(Session(llm=LLMConfig("groq:openai/gpt-oss-120b", "shared-groq"))):
        llm.chat("s", "u")
    with use(Session(llm=LLMConfig("groq:openai/gpt-oss-120b", "someone-else"))):    # 別人自己的 Groq key 不算
        llm.chat("s", "u")
    assert 198_990 <= shared.GROQ.left() <= 199_000
