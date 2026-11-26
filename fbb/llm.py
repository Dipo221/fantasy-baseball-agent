"""呼叫 LLM。沿用第八週作業的做法：429 先等再重試、錯誤訊息遮蔽金鑰、記錄用量。

兩種用法：
- 課程版／本機：沒有指定 → Groq gpt-oss-120b（AISuite），key 從環境變數 GROQ_API_KEY 或 Colab Secrets（Groq）讀。
- 網站版：每個使用者的 Session 帶自己的 LLMConfig（模型＋key）。key 只在這次呼叫裡交給各家的 SDK，
  不放進環境變數（環境變數是整台伺服器共用的），錯誤訊息也會把這把 key 遮掉。

模型字串的前綴決定怎麼呼叫（各家參數不一樣，2026-11 依官方文件與已安裝的 SDK 確認）：
- groq:      AISuite。gpt-oss 可以設 temperature，reasoning_effort="low"。
- openai:    官方 openai SDK。新模型都是推理模型 → 不送 temperature，用 reasoning_effort 控制思考深度。
- gemini:    官方 google-genai SDK（AISuite 的 Gemini 不回傳用量、也不接受 timeout）。Gemini 3 以後官方建議 temperature
             維持預設，用 thinking_level 控制思考。
- anthropic: 官方 anthropic SDK。Claude 5.x 送 temperature 會 400、思考一定開著，用 output_config.effort 控制；
             Opus／Sonnet 開伺服器端備援（拒答時自動改由其他 Claude 模型回答）。
思考用掉的 tokens 也算在回覆上限內，所以非 Groq 的模型上限放大（不然回答會被截斷）。
temperature 在不能設的模型上改成「思考深度」：0（調度員、查核）→ 淺；其他（寫手、回答）→ 中等。
"""
import os
import re
import time

import aisuite as ai

from . import shared
from .session import LLMConfig, current

MODEL = "groq:openai/gpt-oss-120b"
# 網站版可以選的模型：(顯示名稱, 模型字串, 去哪裡申請 key)。每個都要實測過（測試題＋戰報）才加進來。
MODELS = [
    ("Groq｜gpt-oss-120b（有免費額度）", MODEL, "https://console.groq.com/keys"),
    # 2026-11-24 實測：22 題全部選對工具、戰報 2 篇程式核對全過，一題約 1.1 萬 tokens、14 秒（outputs/model_tests/gemini-3.8-flash.json）
    # 免費方案（沒綁帳單）11-24 實測一直回 503 high demand／504，綁帳單的 key 正常 → 選單上註明
    ("Google｜Gemini 3.8 Flash（品質較好；免費方案常忙線）", "gemini:gemini-3.8-flash", "https://aistudio.google.com/apikey"),
    # 2026-11-24 用免費 key 實測：22 題全部選對工具、戰報 2 篇程式核對全過；回答比 3.8 Flash 簡短，會冒出欄位名稱、外文單字（已加程式檢查）
    ("Google｜Gemini 3.5 Flash-Lite（免費方案可用）", "gemini:gemini-3.5-flash-lite", "https://aistudio.google.com/apikey"),
]
# 待測的模型：顯示名稱、每百萬 tokens 的輸入／輸出價格（美元，2026-11-23 官方頁面；None = 用免費額度）
CANDIDATES = {
    MODEL: ("Groq gpt-oss-120b", None, None),
    "gemini:gemini-3.8-flash": ("Gemini 3.8 Flash", 0.75, 3.75),
    "gemini:gemini-3.5-flash-lite": ("Gemini 3.5 Flash-Lite", 0.30, 2.50),
    "openai:gpt-6.2-sol": ("GPT-6.2 Sol", 2.00, 10.00),
    "openai:gpt-6-luna": ("GPT-6 Luna", 0.10, 0.50),
    "anthropic:claude-opus-5-5": ("Claude Opus 5.5", 4.00, 20.00),
    "anthropic:claude-sonnet-5-5": ("Claude Sonnet 5.5", 2.00, 10.00),
    "anthropic:claude-haiku-5-5": ("Claude Haiku 5.5", 0.10, 0.50),
}
PROVIDER_NAMES = {"groq": "Groq", "openai": "OpenAI", "gemini": "Google Gemini", "anthropic": "Anthropic（Claude）"}
KEY_URLS = {"groq": "https://console.groq.com/keys", "openai": "https://platform.openai.com/api-keys",       # 2026-11-24 確認可開
            "gemini": "https://aistudio.google.com/apikey", "anthropic": "https://platform.claude.com/settings/keys"}
CLAUDE_FALLBACK = {"claude-opus-5-5", "claude-sonnet-5-5"}     # 有伺服器端備援的 Claude 模型
MAX_WAIT_SECONDS = 65      # 每分鐘的限制等一下就好；要等更久（每日額度用完）就直接報錯
MAX_ATTEMPTS = 6          # Groq 每分鐘 8,000 tokens 很容易撞到，多試幾次
TIMEOUT = 120             # 秒
USAGE = {"calls": 0, "tokens": 0, "input": 0, "output": 0}
_client = None


def _get_client():
    global _client
    if _client is None:
        if not os.environ.get("GROQ_API_KEY", "").strip():
            try:
                from google.colab import userdata          # Colab：從 Secrets 讀名為 Groq 的金鑰
                os.environ["GROQ_API_KEY"] = (userdata.get("Groq") or "").strip()
            except Exception:
                pass
        if not os.environ.get("GROQ_API_KEY", "").strip():
            raise RuntimeError("找不到 Groq API key：請在 Colab Secrets 新增名為 Groq 的金鑰，或設定環境變數 GROQ_API_KEY。")
        _client = ai.Client(provider_configs={"groq": {"timeout": 90.0, "max_retries": 0}})
    return _client


def _model_and_key():
    """(provider, 模型名稱（不含前綴）, key)。key 是 None 表示用預設的 Groq（環境變數／Colab Secrets）。"""
    cfg = current().llm
    if cfg is None:
        return "groq", MODEL.split(":", 1)[1], None
    if not cfg.api_key.strip():
        raise RuntimeError("還沒有輸入 API key：請在上方選模型並貼上自己的 key。")
    if ":" not in cfg.model:
        raise RuntimeError(f"模型名稱要有廠商前綴（例如 gemini:gemini-3.8-flash），收到：{cfg.model}")
    provider, name = cfg.model.split(":", 1)
    if provider not in PROVIDER_NAMES:
        raise RuntimeError(f"還不支援這家廠商：{provider}")
    return provider, name, cfg.api_key.strip()


def _depth(temperature):
    return "low" if temperature <= 0.0 else "medium"


# ---------- 各家的呼叫：回傳 (文字, 輸入 tokens, 輸出 tokens) ----------
def _call_groq(name, key, system, user, temperature, max_tokens):
    client = _get_client() if key is None else ai.Client(
        provider_configs={"groq": {"api_key": key, "timeout": 90.0, "max_retries": 0}})
    r = client.chat.completions.create(
        model=f"groq:{name}", temperature=temperature, max_completion_tokens=max_tokens, reasoning_effort="low",
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    u = getattr(r, "usage", None)
    return r.choices[0].message.content, getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0


def _call_openai(name, key, system, user, temperature, max_tokens):
    import openai
    client = openai.OpenAI(api_key=key, timeout=TIMEOUT, max_retries=0)
    r = client.chat.completions.create(
        model=name, max_completion_tokens=max(max_tokens * 4, 8000), reasoning_effort=_depth(temperature),
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    u = r.usage
    return r.choices[0].message.content, u.prompt_tokens or 0, u.completion_tokens or 0


def _call_gemini(name, key, system, user, temperature, max_tokens):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=TIMEOUT * 1000))     # 毫秒
    r = client.models.generate_content(
        model=name, contents=user,
        config=types.GenerateContentConfig(
            system_instruction=system, max_output_tokens=max(max_tokens * 4, 8192),
            thinking_config=types.ThinkingConfig(thinking_level=_depth(temperature).upper())))
    u = r.usage_metadata
    total = u.total_token_count or 0
    inp = u.prompt_token_count or 0
    return r.text, inp, total - inp                                    # 輸出含思考 tokens（照輸出計價）


def _call_anthropic(name, key, system, user, temperature, max_tokens):
    import anthropic
    client = anthropic.Anthropic(api_key=key, timeout=TIMEOUT, max_retries=0)
    req = dict(model=name, max_tokens=max(max_tokens * 4, 8000), system=system,
               messages=[{"role": "user", "content": user}], output_config={"effort": _depth(temperature)})
    if name in CLAUDE_FALLBACK:                                        # 拒答時由伺服器自動改用其他 Claude 模型
        r = client.beta.messages.create(**req, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    else:
        r = client.messages.create(**req)
    if r.stop_reason == "refusal":
        raise RuntimeError("Claude 這次拒絕回答（安全規則判斷），請換個問法或換模型再試。")
    text = "".join(b.text for b in r.content if b.type == "text")
    return text, r.usage.input_tokens or 0, r.usage.output_tokens or 0


CALLERS = {"groq": _call_groq, "openai": _call_openai, "gemini": _call_gemini, "anthropic": _call_anthropic}


# ---------- 錯誤處理 ----------
KEY_PATTERNS = r"gsk_[A-Za-z0-9_-]+|sk-[A-Za-z0-9_-]{8,}|AIza[A-Za-z0-9_-]{20,}"     # Groq、OpenAI／Anthropic、Google


def _status(error):
    """HTTP 狀態碼（各家 SDK 放的地方不一樣：status_code、code，或只在訊息裡）。"""
    for attr in ("status_code", "code"):
        v = getattr(error, attr, None)
        if isinstance(v, int):
            return v
    m = re.search(r"Error code: (\d{3})|^(\d{3}) [A-Z_]+", str(error))
    return int(m.group(1) or m.group(2)) if m else None


def _chain(error):
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        yield error
        error = error.__cause__ or error.__context__


def safe_error(error):
    keys = [k for k in (os.environ.get("GROQ_API_KEY", ""), getattr(current().llm, "api_key", "")) if k]
    lines = []
    for e in _chain(error):
        detail = str(e)
        for key in keys:
            detail = detail.replace(key, "[API key 已遮蔽]")
        detail = re.sub(KEY_PATTERNS, "[API key 已遮蔽]", detail)
        lines.append(f"{type(e).__name__} / HTTP {_status(e) or '未提供'}: {detail[:1000]}")
    return "\n".join(lines)


# 也是 429，但等一下不會好：沒有餘額（OpenAI credit_balance_exhausted／insufficient_quota）、Gemini 每日額度（美西午夜才重置）。
# 注意：Gemini 的「每分鐘」限制也寫「You exceeded your current quota, please check your plan and billing details」，
# 所以不能看 quota、billing 這些字（2026-11-24 踩過：每分鐘限制被當成沒餘額，免費 key 測試一半題目直接失敗）；
# 要看 description 的「requests per minute／per day limit exceeded」。Groq 的每日額度是滾動回補（tokens per day (TPD)），等得到就照常等。
GEMINI_DAILY = r"PerDay|per day limit exceeded"
NO_RETRY = r"insufficient_quota|credit_balance|no credits remaining|spending cap|" + GEMINI_DAILY    # spending cap：AI Studio 每月支出上限


OVERLOAD_RETRIES = 3       # 伺服器太忙（503 等）最多重試 3 次：等 5、10、15 秒


def is_overloaded(error):
    """伺服器那邊暫時的問題（Gemini 503「high demand」、Claude 529 overloaded、500／502／504），等一下通常就好。"""
    return any(_status(e) in (500, 502, 503, 504, 529) or re.search(r"UNAVAILABLE|overloaded|high demand", str(e), re.I)
               for e in _chain(error))


def rate_limit_wait(error):
    """429 用量限制：回傳建議等幾秒；不是 429（或等了也沒用）就回傳 None。"""
    if any(re.search(NO_RETRY, str(e)) for e in _chain(error)):
        return None
    for e in _chain(error):
        if _status(e) == 429 or "RESOURCE_EXHAUSTED" in str(e):
            try:
                return float(getattr(e, "response").headers.get("retry-after"))
            except Exception:
                pass
            m = re.search(r"try again in (?:(\d+)m)?([\d.]+)(ms|s)", str(e))             # Groq
            if m:
                return int(m.group(1) or 0) * 60 + float(m.group(2)) / (1000 if m.group(3) == "ms" else 1)
            m = re.search(r"retry in ([\d.]+)s|retryDelay['\": ]+(\d+)s", str(e))        # Gemini
            if m:
                return float(m.group(1) or m.group(2))
            return 20.0
    return None


def chat(system, user, temperature=0.3, max_tokens=2500):
    """呼叫目前 Session 的模型。有備援（公用額度）時，這個模型失敗（額度用完、忙線、key 失效…）就換下一個，
    這一題剩下的呼叫都用新的模型；換過的紀錄放在 usage["fallbacks"]，實際用的模型在 usage["model"]。"""
    while True:
        try:
            return _chat_once(system, user, temperature, max_tokens)
        except RuntimeError as exc:
            run = current()
            cfg = run.llm
            if cfg is None or not cfg.fallbacks or "拒絕" in str(exc):
                raise
            nxt = cfg.fallbacks[0]
            run.llm = LLMConfig(nxt.model, nxt.api_key, fallbacks=cfg.fallbacks[1:])
            reason = re.split(r"[（：，]", str(exc).splitlines()[0])[0][:40]           # 「Google Gemini 這個月的支出上限到了」
            run.usage.setdefault("fallbacks", []).append(f"{model_label(cfg.model)} 暫時不能用（{reason}），改用 {model_label(nxt.model)}")
            print(f"（{run.usage['fallbacks'][-1]}）")


def model_label(model):
    """網站上顯示的模型名稱（MODELS／CANDIDATES 裡有就用中文名稱）。"""
    return CANDIDATES.get(model, (None,))[0] or next((lbl.split("（")[0] for lbl, m, _ in MODELS if m == model), model)


def _chat_once(system, user, temperature=0.3, max_tokens=2500):
    """max_tokens 會被 Groq 算進「每分鐘用量」的預估，設太大很容易撞到 8,000 的上限（其他家會自動放大，見檔案開頭）。"""
    provider, name, key = _model_and_key()
    call = CALLERS[provider]
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            text, inp, out = call(name, key, system, user, temperature, max_tokens)
        except RuntimeError:
            raise
        except Exception as exc:
            too_big = re.search(r"Request too large.*?Limit (\d+), Requested (\d+)", safe_error(exc))
            if too_big and attempt < MAX_ATTEMPTS:          # Groq 413：單次請求超過每分鐘上限 → 調低回覆上限再試
                limit, requested = map(int, too_big.groups())
                new_max = max_tokens - (requested - limit) - 300
                if new_max >= 1200:
                    print(f"（請求太大：{requested} > {limit}，回覆上限從 {max_tokens} 調成 {new_max} 再試）")
                    max_tokens = new_max
                    continue
            if is_overloaded(exc) and attempt <= OVERLOAD_RETRIES:
                print(f"（{PROVIDER_NAMES[provider]} 伺服器暫時太忙，等 {5 * attempt} 秒後重試）")
                time.sleep(5 * attempt)
                continue
            wait = rate_limit_wait(exc)
            if attempt < MAX_ATTEMPTS and wait is not None and wait <= MAX_WAIT_SECONDS:
                wait += 2 * attempt                    # 越後面的重試等越久，避免一直剛好撞到
                print(f"（{PROVIDER_NAMES[provider]} 每分鐘用量到上限，等 {wait:.0f} 秒後重試）")
                time.sleep(wait)
                continue
            if shared.is_shared_groq(provider, key):
                shared.GROQ.observe_error(safe_error(exc))          # 每日額度用完 → 校正網站上顯示的 Groq 剩餘額度
            raise RuntimeError(friendly_error(exc, provider)) from None
        if shared.is_shared_groq(provider, key):
            shared.GROQ.add(inp + out)
        for bag in (USAGE, current().usage):                 # 全部合計（命令列批次用）＋這個使用者這次請求的用量
            for k, v in (("calls", 1), ("tokens", inp + out), ("input", inp), ("output", out)):
                bag[k] = bag.get(k, 0) + v
        current().usage["model"] = f"{provider}:{name}"
        if isinstance(text, str) and text.strip():
            return text.strip()
        print("（模型這次沒有回傳文字，重試一次）")
    raise RuntimeError(f"模型連續 {MAX_ATTEMPTS} 次沒有回傳文字。")


def friendly_error(exc, provider=None):
    """把各家的英文錯誤轉成看得懂的中文；原始訊息附在最後（已遮蔽金鑰）。"""
    detail = safe_error(exc)
    m = re.search(r"tokens per day \(TPD\): Limit (\d+), Used (\d+), Requested (\d+).*?try again in ([\dhms.]+)", detail)
    if m:
        limit, used, req, wait = m.groups()
        wait = re.sub(r"(\d+)\.\d+s", r"\1s", wait.rstrip(".")).replace("h", " 小時 ").replace("m", " 分 ").replace("s", " 秒")
        return (f"Groq 今天的免費額度用完了：每天上限 {int(limit):,} tokens，已用 {int(used):,}，這次需要 {int(req):,}。\n"
                f"額度會陸續回補，約 {wait.strip()}後夠這一次呼叫，但問一題通常要呼叫好幾次（約 3,500～10,000 tokens），"
                "建議過幾個小時或明天再試。")
    if "tokens per minute" in detail or "TPM" in detail:
        return "Groq 每分鐘的用量到上限了（每分鐘 8,000 tokens），等一分鐘再試一次。"
    if provider is None:
        cfg = current().llm
        provider = cfg.provider if cfg else "groq"
    name = PROVIDER_NAMES.get(provider, provider)
    status = next((s for s in map(_status, _chain(exc)) if s), None)
    if status in (401, 403) or re.search(r"invalid.api.key|incorrect api key|API key not valid|authentication", detail, re.I):
        return f"{name} 的 API key 不對或已經失效：請確認貼上的是完整的 key、選的模型和 key 是同一家。"
    if status == 402 or re.search(r"insufficient_quota|credit.balance|no credits", detail, re.I):     # 不看 billing（Gemini 每分鐘限制也有）
        return f"{name} 帳戶的額度或付款設定有問題（餘額不足或還沒設定付款），請到 {name} 的網站確認。"
    if "spending cap" in detail:
        return f"{name} 這個月的支出上限到了（帳號擁有者在 AI Studio 設的），下個月才會恢復，或換一個模型。"
    if is_overloaded(exc):
        return f"{name} 的伺服器現在太忙（對方暫時的問題，不是你的 key 有錯），過幾分鐘再試，或換一個模型。"
    per_min = re.search(r"limit: (\d+), model: [^,]+, description: [^.]*per minute", detail)
    if per_min:
        return f"{name} 免費方案每分鐘最多呼叫 {per_min.group(1)} 次（問一題要呼叫好幾次），等一分鐘再試。"
    if re.search(GEMINI_DAILY, detail):
        return f"{name} 今天的額度用完了：每天美西午夜重置（台灣時間冬天下午 4 點、夏天下午 3 點），之後再試，或換一個模型。"
    if status == 429 or "RESOURCE_EXHAUSTED" in detail:
        return f"{name} 的用量到上限了（每分鐘或每天的額度），過一段時間再試，或換一個模型。"
    if status == 404:
        return f"{name} 找不到這個模型：可能已經下架，或你的帳號還不能用這個模型。"
    return f"{name} 呼叫失敗：\n" + detail
