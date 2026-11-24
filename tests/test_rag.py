"""RAG 檢索：中文口語問法也要找到正確的名詞。需要 EmbeddingGemma-2（第一次會下載），載入失敗就略過。"""
import pytest

CASES = {
    "什麼是 xwOBA？": "expected-woba",
    "Barrel 是什麼意思": "barrel",
    "打者運氣好不好要看什麼數據": {"expected-batting-average", "expected-woba", "babip"},
    "投手的 FIP 跟 ERA 差在哪": "fielding-independent-pitching",
    "球員進了 15 天傷兵名單代表什麼": "15-day-injured-list",
    "強擊球率多少算好": "hard-hit-rate",
    "為什麼有些投手 ERA 很高但其實投得不錯": {"fielding-independent-pitching", "expected-era"},
    "全壘打在我們聯盟值幾分": {"league-rules-1", "league-rules-3"},
}


@pytest.fixture(scope="module")
def search():
    try:
        from fbb.rag import search
        search("test")
        return search
    except Exception as e:                                   # 沒有模型或沒網路
        pytest.skip(f"EmbeddingGemma-2 載入失敗：{e}")


@pytest.mark.parametrize("question", list(CASES))
def test_top3_contains_expected(search, question):
    want = CASES[question]
    want = {want} if isinstance(want, str) else want
    got = [d["id"] for d in search(question, k=3)]
    assert want & set(got), f"{question} → {got}"


def test_ascii_names_match_whole_words():
    from fbb.rag import _contains
    assert not _contains("投手的 era 很高", "e") and not _contains("era", "er") and _contains("什麼是 xwoba？", "xwoba")


def test_zero_gpu_falls_back_to_keywords(monkeypatch):
    """聯盟版在 ZeroGPU 上：借不到 GPU（額度用完、排隊逾時）時只用名稱比對，名詞解釋照樣能用；本機出錯則照樣報錯。"""
    from fbb import rag

    def no_gpu(texts):
        raise RuntimeError("ZeroGPU quota exceeded")
    monkeypatch.setattr(rag, "_encode", no_gpu)
    monkeypatch.setattr(rag, "ZERO_GPU", True)
    assert rag.search("xwOBA 是什麼？")[0]["id"] == "expected-woba"
    monkeypatch.setattr(rag, "ZERO_GPU", False)
    with pytest.raises(RuntimeError):
        rag.search("xwOBA 是什麼？")
