from __future__ import annotations

import hashlib
import re


TOKEN_RE = re.compile(r"[a-zA-Z0-9_.:/\\-]+")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


def normalize_text(text: str) -> str:
    return " ".join(text.casefold().split())


def tokenize(text: str) -> list[str]:
    normalized = normalize_text(text)
    tokens = [token for token in TOKEN_RE.findall(normalized) if len(token) > 2]
    for run in CJK_RE.findall(normalized):
        if len(run) == 1:
            tokens.append(run)
            continue
        tokens.extend(run[index:index + 2] for index in range(len(run) - 1))
        if len(run) >= 3:
            tokens.extend(run[index:index + 3] for index in range(len(run) - 2))
    return list(dict.fromkeys(tokens))


def problem_fingerprint(text: str) -> str:
    tokens = sorted(set(tokenize(text)))
    digest = hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()
    return digest[:16]
