"""채팅 한 줄을 받아서, 성격 저장공간에서 '지금 떠올려야 할 것'을 골라내는 모듈.

사람이 말을 들으면 관련된 기억과 원칙이 떠오르는 것처럼,
채팅과 관련 있는 항목만 골라서 AI에게 판단 재료로 넘긴다.
(외부 라이브러리 없이 한국어에서도 잘 동작하도록 글자 단위로 비교한다.)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .persona import Persona

_STRIP = re.compile(r"[\s\W_]+", re.UNICODE)


def norm(text: str) -> str:
    return _STRIP.sub("", str(text).lower())


def bigrams(text: str) -> set[str]:
    t = norm(text)
    if len(t) < 2:
        return {t} if t else set()
    return {t[i:i + 2] for i in range(len(t) - 1)}


# 각 섹션에서 비교할 글 칸
TEXT_FIELDS = {
    "rules": ["rule"],
    "topics": ["topic"],
    "knowledge": ["title", "content"],
    "memories": ["title", "content"],
    "examples": ["chat"],
    "lessons": ["chat", "situation"],
}
# 섹션별로 최대 몇 개까지 떠올릴지
TOP_K = {"rules": 4, "topics": 3, "knowledge": 3, "memories": 2, "examples": 3, "lessons": 3}


def score(chat: str, chat_bi: set[str], entry: dict, fields: list[str]) -> float:
    chat_n = norm(chat)
    s = 0.0
    for kw in entry.get("keywords") or []:
        k = norm(kw)
        if k and k in chat_n:
            s += 3.0 + min(len(k), 4) * 0.25  # 긴 키워드일수록 확실한 신호
    if chat_bi:
        text = " ".join(str(entry.get(f, "")) for f in fields)
        overlap = len(chat_bi & bigrams(text))
        s += 2.0 * overlap / len(chat_bi)
    return s


@dataclass
class Recall:
    """채팅 하나에 대해 떠올린 것들."""
    core_rules: list[dict] = field(default_factory=list)      # 항상 지키는 절대 원칙
    rules: list[dict] = field(default_factory=list)
    topics: list[dict] = field(default_factory=list)
    knowledge: list[dict] = field(default_factory=list)
    memories: list[dict] = field(default_factory=list)
    examples: list[dict] = field(default_factory=list)
    lessons: list[dict] = field(default_factory=list)

    def ids(self) -> list[str]:
        out = []
        for name in ("core_rules", "rules", "topics", "knowledge", "memories", "examples", "lessons"):
            out += [str(e.get("id")) for e in getattr(self, name)]
        return out

    @property
    def forbidden(self) -> list[dict]:
        return [t for t in self.topics if t.get("level") == "forbidden"]


class Retriever:
    def __init__(self, persona: Persona, min_score: float = 0.9):
        self.persona = persona
        self.min_score = min_score

    def recall(self, chat: str) -> Recall:
        chat_bi = bigrams(chat)
        r = Recall()
        for section, fields in TEXT_FIELDS.items():
            items = self.persona.items(section)
            if section == "rules":
                r.core_rules = [e for e in items if int(e.get("priority", 1)) >= 3]
                items = [e for e in items if int(e.get("priority", 1)) < 3]
            scored = [(score(chat, chat_bi, e, fields), e) for e in items]
            # 주제는 키워드가 정확히 걸렸을 때만 (오탐으로 엉뚱한 주제를 피하지 않도록)
            if section == "topics":
                scored = [(s, e) for s, e in scored
                          if any(norm(k) and norm(k) in norm(chat) for k in e.get("keywords") or [])]
            scored = [x for x in scored if x[0] >= self.min_score]
            scored.sort(key=lambda x: (-x[0], -int(x[1].get("priority", 1))))
            setattr(r, section, [e for _s, e in scored[:TOP_K[section]]])
        return r
