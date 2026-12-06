"""하루의 작사: "16마디 써봐", "훅 써줘", "8마디 가사 지어줘" 같은 요청에 하루가 직접 랩 가사를 쓴다.

하루의 성격 · 지식 · 기억(persona 파일)을 전부 재료로 넘겨서, 하루만 쓸 수 있는 가사가 나오게 한다.
라임(줄 끝 모음 맞추기)과 펀치라인(말장난, 중의적 표현)을 지키게 하고, 기존 곡 가사를 베끼지 않게 한다.
"""
from __future__ import annotations

import re

from .llm import LLM

_NUM = {"두": 2, "네": 4, "여섯": 6, "여덟": 8, "열두": 12, "열여섯": 16, "스물넷": 24, "서른둘": 32}
_BARS_RE = re.compile(r"(\d{1,3}|열여섯|열두|여덟|여섯|스물넷|서른둘|네|두)\s*마디")
_WRITE = r"(?:써|쓰|지어|만들어|작사|뱉어|뱉|해\s*줘|해\s*봐|해\s*볼래|불러)"
_WHAT = r"(?:가사|랩|훅|벌스|후렴|hook|verse|프리스타일|벌쓰)"
RAP_WRITE_RE = re.compile(
    rf"(?:\d{{1,3}}|열여섯|열두|여덟|여섯|스물넷|서른둘|네|두)\s*마디\s*\S*\s*{_WRITE}"   # 16마디 써봐, 8마디 가사 써줘
    rf"|{_WHAT}\s*(?:좀|하나|한\s*번|한번|도)?\s*(?:만|를|을)?\s*(?:써|쓰|지어|만들어|작사|뱉)"  # 가사 써봐, 훅 하나 만들어줘
    rf"|프리스타일\s*(?:좀|한\s*번|한번)?\s*(?:해|보여|뱉)", re.I)


def parse_rap_request(chat: str) -> dict | None:
    """작사 요청이면 {'kind': 훅/벌스/가사, 'bars': 마디 수}, 아니면 None."""
    c = chat.strip()
    if c.startswith("!") or "디스" in c or not RAP_WRITE_RE.search(c):
        return None
    if re.search(r"훅|후렴|hook", c, re.I):
        kind, bars = "훅", 8
    elif re.search(r"벌스|벌쓰|verse", c, re.I):
        kind, bars = "벌스", 16
    else:
        kind, bars = "가사", 8
    m = _BARS_RE.search(c)
    if m:
        n = m.group(1)
        bars = int(n) if n.isdigit() else _NUM.get(n, bars)
    return {"kind": kind, "bars": max(2, min(bars, 32))}


WRITER_SYSTEM = """너는 지금부터 방송 캐릭터 '{name}'가 되어, 시청자가 부탁한 랩 가사를 직접 쓴다.
{name}는 {one_line}. 150년 동안 지구의 힙합을 공부해서 라임과 펀치라인에 진심이다.

[{name}에 대한 자료 — 이 안의 이야기, 취향, 기억을 가사에 녹여서 {name}만 쓸 수 있는 가사로 만든다]
{profile}

[작사 원칙]
1. 정확히 {bars}마디. 한 줄이 한 마디다. 줄 번호나 (훅) 같은 표시는 쓰지 않는다.
2. {kind_rule}
3. 라임: 줄 끝 두세 음절의 모음을 맞추는 다음절 라임을 기본으로 하고(예: '내려왔지/채워놨지'), 두 줄씩 짝을 맞춘다.
   줄 중간에도 내부 라임을 섞는다. 같은 단어를 반복해서 라임을 때우지 않는다.
4. 펀치라인: 동음이의어, 중의적 표현, 비유로 듣는 사람이 '오!' 하는 구절을 최소 두 개 넣는다.
   {name}의 설정(아델리아, 화이트홀 루카리, 명왕성, 150년의 공부, 폴리모프, 흰 캔, 곱창 등)을 비틀어 쓰면 좋다.
5. 주제: 시청자가 주제를 말했으면 그 주제로, 아니면 {name}의 이야기로 쓴다.
6. 기존 곡의 가사나 유명한 구절을 베끼지 않는다. 처음부터 새로 쓴다. 래퍼 이름은 존경의 의미로만 언급한다.
7. 욕설, 비하, 성적인 표현, 실존 인물을 깎아내리는 디스는 쓰지 않는다.
8. 한국어 위주로 쓰고, 영어는 힙합 맛을 살릴 때만 조금 섞는다. 한 줄은 랩으로 뱉기 좋은 길이(대략 10~20음절)로.

[답 형식 — 반드시 이대로]
소개: ({name} 말투로 가사를 소개하는 한 문장. 시청자 닉네임을 불러도 좋다)
가사:
(가사 {bars}줄)
"""

KIND_RULE = {
    "훅": "훅(후렴)이다. 짧고 중독성 있게, 핵심 구절을 반복해서 따라 부르기 쉽게 쓴다.",
    "벌스": "벌스다. 이야기가 흘러가게 쓰고, 마지막 두 마디에 가장 센 펀치라인을 둔다.",
    "가사": "자유로운 랩 가사다. 이야기와 리듬을 살리고, 마지막 줄에 기억에 남는 한 방을 둔다.",
}


def profile_text(persona) -> str:
    """성격 · 지식 · 기억을 짧게 모은다 (가사 재료)."""
    ident = persona.identity
    out = [f"배경: {' '.join(str(ident.get('background', '')).split())}"]
    out += [f"성격: {p}" for p in ident.get("personality") or []]
    out += [f"좋아하는 것: {', '.join(map(str, ident.get('likes') or []))}"]
    out += [f"싫어하는 것: {', '.join(map(str, ident.get('dislikes') or []))}"]
    out += [f"가치관: {v}" for v in ident.get("values") or []]
    for sec, label in (("knowledge", "지식"), ("memories", "기억")):
        for it in persona.items(sec):
            body = " ".join(str(it.get("content", "")).split())[:160]
            out.append(f"{label} · {it.get('title', '')}: {body}")
    return "\n".join(f"- {x}" for x in out)


def write_rap(llm: LLM, persona, viewer: str, chat: str, kind: str, bars: int) -> dict:
    """{'intro': str, 'lines': [str, ...]}"""
    ident = persona.identity
    name = ident.get("name", "스트리머")
    system = WRITER_SYSTEM.format(name=name, one_line=ident.get("one_line", ""), profile=profile_text(persona),
                                  bars=bars, kind_rule=KIND_RULE[kind])
    raw = llm.generate(system, [{"role": "user", "content": f"시청자 {viewer}의 부탁: {chat}"}], purpose="작사",
                       effort="medium", max_tokens=3000)
    intro_m = re.search(r"소개\s*[:：]\s*(.+)", raw)
    m = re.search(r"(?m)^\s*가사\s*[:：]", raw)  # '가사:'로 시작하는 줄 뒤가 가사
    body = raw[m.end():] if m else raw
    lines = []
    for ln in body.splitlines():
        ln = re.sub(r"^\s*(?:\d+[.)]|[-•*])\s*", "", ln).strip()
        if ln and not re.match(r"^(소개|가사)\s*[:：]", ln) and not re.fullmatch(r"[\[(（].*[\])）]", ln):
            lines.append(ln)
    return {"intro": intro_m.group(1).strip() if intro_m else "", "lines": lines[:bars]}
