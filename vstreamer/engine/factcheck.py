"""시청자에게 배운 것을 웹 검색으로 사실 확인한다.

Claude API의 웹 검색 도구(서버에서 검색까지 해줌)를 쓴다. config.yaml의 llm이 anthropic일 때만 동작한다.
웹 검색은 토큰 비용과 별도로 검색 횟수만큼 요금이 붙는다 (후보 하나당 최대 max_uses번).
"""
from __future__ import annotations

import re

from .llm import LLM, LLMError

VERIFY_SYSTEM = """너는 사실 확인 담당이다. 방송 시청자가 알려준 정보가 사실인지 웹 검색으로 확인한다.
믿을 만한 출처(공식 사이트, 주요 언론, 음악 데이터베이스, 백과사전 등)를 우선한다.
검색해도 확실하지 않으면 '확인불가'로 판정한다. 추측으로 '사실'이라고 하지 않는다.

반드시 아래 형식으로만 답한다.
판정: 사실 / 틀림 / 확인불가 중 하나
정리: (사실이면 방송 캐릭터가 배울 수 있게 정확한 내용을 한두 문장으로. 틀리면 실제로는 어떤지 한 문장)
"""

SEARCH_TOOL = {"type": "web_search_20260209", "name": "web_search", "max_uses": 3}


def search_ask(llm: LLM, system: str, question: str, purpose: str, max_uses: int = 3,
               effort: str = "medium", timeout: int = 180, max_tokens: int = 4000) -> tuple[str, list[str]]:
    """웹 검색을 써서 질문에 답하게 한다. (답 글, 출처 주소들)"""
    if llm.provider != "anthropic":
        raise LLMError("웹 검색은 config.yaml의 llm.provider가 anthropic일 때만 쓸 수 있어요.")
    messages = [{"role": "user", "content": question}]
    body = {"model": llm.model, "max_tokens": max_tokens, "system": system, "messages": messages,
            "tools": [{**SEARCH_TOOL, "max_uses": max_uses}], "output_config": {"effort": effort}}
    text, sources = "", []
    for _ in range(3):  # 검색이 길어지면 서버가 잠시 멈추고(pause_turn) 이어서 하라고 한다
        data = llm.anthropic(body, timeout=timeout, purpose=purpose)
        content = data.get("content") or []
        for b in content:
            if b.get("type") == "text":
                text += b.get("text", "")
            elif b.get("type") == "web_search_tool_result" and isinstance(b.get("content"), list):
                sources += [r.get("url") for r in b["content"] if r.get("type") == "web_search_result" and r.get("url")]
        if data.get("stop_reason") != "pause_turn":
            break
        messages.append({"role": "assistant", "content": content})
    return text, list(dict.fromkeys(sources))


RAP_SYSTEM = """너는 방송 도우미다. 이름이 주어지면 웹 검색으로, 그 사람(래퍼, 가수, 스트리머, 유튜버 등)이 랩을 하는 영상이나
랩 콘텐츠(유튜브 영상, 음원, 방송 클립 등)가 실제로 있는지 확인한다. 같은 이름의 다른 사람과 헷갈리지 않게 조심한다.
반드시 아래 형식으로만 답한다.
결과: 있음 / 없음 / 모름 중 하나
설명: (있으면 어떤 랩 콘텐츠인지 한 문장. 없거나 모르면 비워둔다)
"""

# '○○이 하루보다 랩 잘해' → ○○ (하루가 더 잘한다는 칭찬은 해당 안 됨)
RAP_COMPARE_RE = re.compile(r"^\s*(.{1,20}?)\s*(?:이|가|은|는|님이|님은)?\s+하루보다\s*(?:랩|래핑|플로우)\S*\s*(?:을|를)?\s*(?:훨씬|더|좀|진짜)*\s*잘")


RAP_COMPARE_RE2 = re.compile(r"하루보다\s+(.{1,20}?)\s*(?:이|가|님이)\s+(?:랩|래핑|플로우)\S*\s*(?:을|를)?\s*(?:훨씬|더|좀|진짜)*\s*잘")


def rap_compare_name(chat: str) -> str | None:
    m = RAP_COMPARE_RE.search(chat) or RAP_COMPARE_RE2.search(chat)
    if not m:
        return None
    name = m.group(1).strip().strip("\"'“”")
    return name if name and name not in ("내", "나", "제", "저", "내가", "제가") else None


def rap_check(llm: LLM, name: str) -> dict:
    """{'result': 있음/없음/모름, 'about': str, 'sources': [...]}. 방송 중이라 짧게 (검색 최대 2번)."""
    text, sources = search_ask(llm, RAP_SYSTEM, f"이름: {name}", purpose="랩 검색",
                               max_uses=2, effort="low", timeout=40, max_tokens=1500)
    m = re.search(r"결과\s*[:：]\s*(있음|없음|모름)", text)
    s = re.search(r"설명\s*[:：]\s*(.+)", text)
    return {"result": m.group(1) if m else "모름", "about": s.group(1).strip()[:200] if s else "", "sources": sources[:3]}


def verify(llm: LLM, fact: str, context_chat: str = "") -> dict:
    """{'verdict': 사실/틀림/확인불가, 'summary': str, 'sources': [url,...]}"""
    if llm.provider != "anthropic":
        raise LLMError("사실 확인(웹 검색)은 config.yaml의 llm.provider가 anthropic일 때만 쓸 수 있어요.")
    q = f"확인할 정보: {fact}"
    if context_chat:
        q += f"\n(시청자가 원래 한 말: {context_chat})"
    text, sources = search_ask(llm, VERIFY_SYSTEM, q, purpose="사실확인")
    m = re.search(r"판정\s*[:：]\s*(사실|틀림|확인불가)", text)
    s = re.search(r"정리\s*[:：]\s*(.+)", text, re.S)
    return {"verdict": m.group(1) if m else "확인불가",
            "summary": (s.group(1).strip() if s else text.strip())[:400],
            "sources": sources[:3]}


# ---------- 가사 중 와닿는 구절 ----------
LYRIC_SYSTEM = """너는 방송 캐릭터 '{name}'의 음악 감상 도우미다. {name}: {who}

할 일:
1. 시청자 채팅(필요하면 최근 방송 흐름도)을 보고 어떤 노래를 묻는지 알아낸다.
2. 웹 검색(가사 사이트, 포털의 음악 정보 등)으로 그 노래의 가사를 직접 확인한다. 기억에 의존해 가사를 지어내지 않는다.
3. {name}의 입장에서 가장 마음에 드는 구절 하나를 스스로 고르고, 왜 와닿는지 {name}의 생각으로 해석한다.

지킬 것:
- 저작권 때문에 가사 전체나 여러 줄을 옮기지 않는다. 인용은 고른 구절의 짧은 일부(20자 이내)만 쓴다.
- 노래를 특정할 수 없으면 결과를 '노래모름'으로, 가사를 확인하지 못했으면 '모름'으로 한다. 추측으로 채우지 않는다.

반드시 아래 형식으로만 답한다.
결과: 찾음 / 모름 / 노래모름 중 하나
노래: 가수 - 제목
부분: (노래의 어느 부분인지와 무슨 내용인지 한 문장. 가사를 옮기지 말고 설명으로)
인용: (짧은 인용. 없으면 비운다)
이유: ({name}가 왜 이 부분이 와닿는지 두세 문장)
"""

# '○○ 가사 중에 어디가 와닿아?', '이 노래 가사에서 제일 좋아하는 구절 뭐야?', '펀치라인 뭐가 최고야?'
_LYRIC_WORD = re.compile(r"가사|구절|펀치라인|벌스")
_LYRIC_ASK = re.compile(r"와\s*닿|좋아하는|제일 좋|가장 좋|젤 좋|마음에 드|인상\s*깊|최애|꽂히|꽂힌|어디가|어느 부분|어느 구절|골라|최고|감동")


def is_lyric_ask(chat: str) -> bool:
    c = chat.strip()
    return not c.startswith("!") and bool(_LYRIC_WORD.search(c) and _LYRIC_ASK.search(c))


def lyric_pick(llm: LLM, chat: str, context: str, name: str, who: str) -> dict:
    """{'result': 찾음/모름/노래모름, 'song', 'part', 'quote', 'why', 'sources'}. 가사 원문은 돌려주지 않는다."""
    q = f"시청자 채팅: {chat}"
    if context:
        q += f"\n최근 방송 흐름:\n{context}"
    text, sources = search_ask(llm, LYRIC_SYSTEM.format(name=name, who=who), q, purpose="가사 검색",
                               max_uses=3, effort="low", timeout=60, max_tokens=2000)

    def field(k: str) -> str:
        m = re.search(rf"^{k}\s*[:：]\s*(.*)$", text, re.M)
        return m.group(1).strip() if m else ""
    w = re.search(r"이유\s*[:：]\s*(.+)", text, re.S)
    why = " ".join(w.group(1).split())[:400] if w else ""
    result = field("결과")
    result = result if result in ("찾음", "모름", "노래모름") else "모름"
    return {"result": result, "song": field("노래")[:80], "part": field("부분")[:200],
            "quote": field("인용").strip("\"'“”")[:30], "why": why, "sources": sources[:3]}
