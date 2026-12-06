"""게임 공통: 결과 형식, 한글 도우미, AI 수 고르기."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"


@dataclass
class GameResult:
    note: str = ""            # 하루(AI)에게 주는 상황 설명 — 이걸 보고 하루가 직접 반응을 말한다
    display: str = ""         # 방송 화면(OBS 텍스트)에 띄울 것 — 보드판, 문제, 점수
    say: str | None = None    # 이 대사를 그대로 말한다 (AI를 다시 부르지 않음)
    silent: bool = False      # 답하지 않고 넘김 (오답, 투표 등)
    flags: list[str] = field(default_factory=list)
    ended: bool = False


def is_hangul(ch: str) -> bool:
    return "가" <= ch <= "힣"


def chosung(word: str) -> str:
    return "".join(CHO[(ord(c) - 0xAC00) // 588] if is_hangul(c) else c for c in word)


def norm(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", str(text).lower())


def dueum(ch: str) -> set[str]:
    """두음법칙: '력'으로 끝나면 '역'으로도 시작할 수 있다."""
    if not is_hangul(ch):
        return {ch}
    code = ord(ch) - 0xAC00
    cho, jung, jong = code // 588, (code % 588) // 28, code % 28
    out = {ch}
    make = lambda c: chr(0xAC00 + (c * 21 + jung) * 28 + jong)
    y_vowels = {2, 6, 7, 12, 17, 20}  # ㅑ ㅕ ㅖ ㅛ ㅠ ㅣ
    if cho == 5:  # ㄹ
        out.add(make(2))                        # ㄹ → ㄴ
        if jung in y_vowels:
            out.add(make(11))                   # ㄹ → ㅇ
    elif cho == 2 and jung in y_vowels:         # ㄴ → ㅇ
        out.add(make(11))
    return out


def pick_with_ai(llm, persona_line: str, game: str, board_text: str, candidates: list[str]) -> tuple[str, str]:
    """후보 수 중 하나를 하루(AI)가 직접 골라서 한마디와 함께 돌려준다. (수, 대사)

    AI가 없거나 엉뚱한 수를 고르면 첫 번째 후보(규칙으로 분석한 최선의 수)를 쓴다.
    """
    if not candidates:
        return "", ""
    if llm.provider == "dryrun":
        return candidates[0], f"음… 하루는 {candidates[0]}!"
    system = (f"{persona_line}\n지금 방송에서 시청자와 {game}을(를) 두고 있다. 아래 판을 보고, 후보 수 중 하나를 골라라.\n"
              "후보는 규칙으로 분석해서 좋아 보이는 순서로 정렬돼 있다. 그대로 따라도 되고 네 판단으로 다른 후보를 골라도 된다.\n"
              "반드시 아래 형식으로만 답하라.\n수: (후보 중 하나를 그대로)\n말: (방송에서 할 짧은 한두 문장. 하루 말투로, 수를 고른 이유나 기분)")
    user = f"[판]\n{board_text}\n\n[후보 수]\n" + ", ".join(candidates)
    try:
        out = llm.generate(system, [{"role": "user", "content": user}], purpose="게임")
    except Exception:
        return candidates[0], ""
    m = re.search(r"수\s*[:：]\s*(\S+)", out)
    s = re.search(r"말\s*[:：]\s*(.+)", out, re.S)
    move = m.group(1).strip().strip("`'\".,") if m else ""
    talk = s.group(1).strip() if s else ""
    if move not in candidates:
        lower = {c.lower(): c for c in candidates}
        move = lower.get(move.lower(), candidates[0])
    return move, talk
