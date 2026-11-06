"""呼叫 Groq gpt-oss-120b（AISuite）。沿用第八週作業的做法：429 先等再重試、錯誤訊息遮蔽金鑰、記錄用量。"""
import os
import re
import time

import aisuite as ai

MODEL = "groq:openai/gpt-oss-120b"
MAX_WAIT_SECONDS = 65      # 每分鐘的限制等一下就好；要等更久（每日額度用完）就直接報錯
MAX_ATTEMPTS = 3
USAGE = {"calls": 0, "tokens": 0}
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


def safe_error(error):
    lines, seen = [], set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        detail = str(error)
        key = os.environ.get("GROQ_API_KEY", "")
        if key:
            detail = detail.replace(key, "[API key 已遮蔽]")
        detail = re.sub(r"gsk_[A-Za-z0-9_-]+", "[API key 已遮蔽]", detail)
        lines.append(f"{type(error).__name__} / HTTP {getattr(error, 'status_code', '未提供')}: {detail[:1000]}")
        error = error.__cause__ or error.__context__
    return "\n".join(lines)


def rate_limit_wait(error):
    """Groq 429 用量限制：回傳建議等幾秒；不是 429 就回傳 None。"""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if getattr(error, "status_code", None) == 429:
            try:
                return float(getattr(error, "response").headers.get("retry-after"))
            except Exception:
                pass
            m = re.search(r"try again in (?:(\d+)m)?([\d.]+)(ms|s)", str(error))
            if m:
                return int(m.group(1) or 0) * 60 + float(m.group(2)) / (1000 if m.group(3) == "ms" else 1)
            return 20.0
        error = error.__cause__ or error.__context__
    return None


def chat(system, user, temperature=0.3, max_tokens=4000):
    client = _get_client()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            r = client.chat.completions.create(
                model=MODEL, temperature=temperature, reasoning_effort="low", max_completion_tokens=max_tokens,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        except Exception as exc:
            wait = rate_limit_wait(exc)
            if attempt < MAX_ATTEMPTS and wait is not None and wait <= MAX_WAIT_SECONDS:
                print(f"（Groq 每分鐘用量到上限，等 {wait:.0f} 秒後重試）")
                time.sleep(wait + 1)
                continue
            raise RuntimeError("Groq 呼叫失敗：\n" + safe_error(exc)) from None
        USAGE["calls"] += 1
        USAGE["tokens"] += getattr(getattr(r, "usage", None), "total_tokens", 0) or 0
        text = r.choices[0].message.content
        if isinstance(text, str) and text.strip():
            return text.strip()
        print("（模型這次沒有回傳文字，重試一次）")
    raise RuntimeError(f"模型連續 {MAX_ATTEMPTS} 次沒有回傳文字。")
