"""名詞解釋與聯盟規則的 RAG：EmbeddingGemma-2 向量檢索 ＋ 名稱關鍵字比對，兩種排名用 RRF 合併（沿用 HW07 的做法）。

資料來源（data/glossary/）：
- mlb_glossary.json：MLB.com 官方名詞表的定義原文（英文）＋網址；zh_names 中文名稱、zh_tags 中文概念標籤（AI 協助整理，
  讓「運氣好不好」這種口語問法也找得到 BABIP、預期數據）。
- league_rules.md：聯盟計分規則，由 fbb/rules_doc.py 從聯盟設定產生。
回答時附上 url，讓使用者可以點回官方原文。
"""
import json
import os
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

GLOSSARY = Path(__file__).resolve().parent.parent / "data" / "glossary"
MODEL_ID = "google/embeddinggemma-2"
DOCUMENT_TEMPLATE = "title: {title} | text: {text}"
QUERY_TEMPLATE = "task: search result | query: {question}"


def documents():
    docs = []
    for e in json.loads((GLOSSARY / "mlb_glossary.json").read_text(encoding="utf-8")):
        text = " ".join(x for x in (e["definition"], e["why_useful"], e["in_the_field"]) if x)
        eng = e["slug"].replace("-", " ")
        tags = e.get("zh_tags", "")
        docs.append({"id": e["slug"], "title": f"{e['zh_names']}（{eng}）" + (f"｜{tags}" if tags else ""),
                     "names": e["zh_names"].split("、") + [eng], "tags": [t for t in tags.split("、") if t],
                     "text": text, "source": e["url"]})
    rules = (GLOSSARY / "league_rules.md").read_text(encoding="utf-8")
    for i, part in enumerate(re.split(r"\n(?=## )", rules)):
        head = part.strip().splitlines()[0].lstrip("# ").strip()
        docs.append({"id": f"league-rules-{i}", "title": f"聯盟規則：{head}", "names": [head], "tags": ["聯盟規則", "計分", "扣幾分", "值幾分"],
                     "text": part.strip(),
                     "source": "聯盟設定（ESPN），由 fbb/rules_doc.py 產生"})
    return docs


@lru_cache(maxsize=1)
def _model():
    import torch
    from sentence_transformers import SentenceTransformer
    # Hugging Face ZeroGPU 上 torch.cuda.is_available() 可能是假的（模擬模式，GPU 只在 @spaces.GPU 函式裡才有）→ 一律 CPU
    device = "cuda" if torch.cuda.is_available() and not os.environ.get("SPACES_ZERO_GPU") else "cpu"
    # 沿用 HW07：GPU 支援才用 bfloat16；CPU 用 bfloat16 反而很慢（5 份文件 30 秒），一律 float32
    dtype = torch.bfloat16 if device == "cuda" and torch.cuda.is_bf16_supported() else torch.float32
    return SentenceTransformer(MODEL_ID, token=False, device=device,
                               config_kwargs={"vision_config": None, "audio_config": None},
                               model_kwargs={"attn_implementation": "eager", "dtype": dtype})


def _encode(texts):
    v = _model().encode(texts, prompt="", convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
    return np.ascontiguousarray(v, dtype=np.float32)


@lru_cache(maxsize=1)
def _index():
    import faiss
    docs = documents()
    cache = GLOSSARY / "index_vectors.npy"
    meta = GLOSSARY / "index_meta.json"
    sig = [d["id"] + str(len(d["text"])) for d in docs]
    if cache.exists() and meta.exists() and json.loads(meta.read_text()) == sig:
        vecs = np.load(cache)
    else:                                                   # 文件有變動才重算向量
        vecs = _encode([DOCUMENT_TEMPLATE.format(title=d["title"], text=d["text"]) for d in docs])
        np.save(cache, vecs)
        meta.write_text(json.dumps(sig))
    index = faiss.IndexFlatIP(vecs.shape[1])
    index.add(vecs)
    return docs, index


def _contains(q, name):
    """英文名稱要整個單字相符（不然「ERA」裡的「E」「ER」會被當成失誤、自責分）；中文名稱用子字串比對。"""
    if re.fullmatch(r"[\x00-\x7f]+", name):
        return re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", q) is not None
    return name in q


def _keyword_rank(question, docs):
    """名稱比對：問題裡出現某個名詞的中文或英文名稱（例如「強擊球率」「xwOBA」），那份文件排前面。名稱越長越具體。"""
    q = question.lower()
    hits = []
    for i, d in enumerate(docs):
        best = max((len(n) for n in d["names"] if n and _contains(q, n.lower())), default=0)
        best = best or max((len(t) / 10 for t in d.get("tags", []) if t and _contains(q, t.lower())), default=0)   # 標籤命中排在名稱命中之後
        if best:
            hits.append((-best, i))
    return [i for _, i in sorted(hits)]


def search(question, k=3):
    docs, index = _index()
    qv = _encode([QUERY_TEMPLATE.format(question=question.strip())])
    _, ids = index.search(qv, min(20, len(docs)))
    rankings = [list(ids[0]), _keyword_rank(question, docs)]
    scores = {}
    for ranking in rankings:                                # RRF：每個排名給 1/(60+名次)
        for r, i in enumerate(ranking):
            scores[i] = scores.get(i, 0) + 1 / (60 + r)
    top = sorted(scores, key=lambda i: -scores[i])[:k]
    return [{**docs[i], "score": round(scores[i], 4)} for i in top]
