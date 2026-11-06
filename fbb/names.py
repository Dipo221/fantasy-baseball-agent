"""球員名字比對：ESPN、MLB、Statcast 的名字寫法不完全一樣（重音符號、Jr. 的點、縮寫）。"""
import re
import unicodedata


def norm(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)
