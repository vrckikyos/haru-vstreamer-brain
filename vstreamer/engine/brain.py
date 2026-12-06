"""스트리머의 '두뇌': 채팅 한 줄 → 떠올리기 → 스스로 생각해서 답하기 → 스스로 점검 → 기록.

방송 프로그램(채팅 수집기, TTS, 아바타)은 이 클래스의 respond() 하나만 부르면 된다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .llm import LLM, LLMError
from .memory_db import MemoryDB
from .factcheck import is_lyric_ask, lyric_pick, rap_check, rap_compare_name
from .games import GameManager
from .music import MusicStore
from .rapwriter import parse_rap_request, write_rap
from .persona import Persona
from .prompt import LEARN_CONTENT, LEARN_FACT, LEARN_VIEWER, build_system_parts, build_user
from .retriever import Recall, Retriever, bigrams, norm


@dataclass
class Reply:
    text: str                      # 방송에서 말할 대사 ("" 이면 이번 채팅은 넘어감)
    recall: Recall
    flags: list[str] = field(default_factory=list)
    log_id: int | None = None
    song: dict | None = None       # 노래 신청이 접수됐으면 {"artist", "title", "id", "count", "status"}
    display: str = ""              # 방송 화면(게임판, 문제 등)에 띄울 글. overlay 파일에도 저장됨


SONG_COMMAND = "!하루야노래해"
SONG_FORMAT = f"{SONG_COMMAND} [가수] - [곡제목]"
CONTENT_COMMAND = "!하루야해줘"   # 예: !하루야해줘 마인크래프트 같이 하자


def parse_song_request(chat: str) -> tuple[str, str] | None:
    """'!하루야노래해 [가수] - [곡제목]' → (가수, 곡제목). 대괄호는 있어도 없어도 된다."""
    body = chat.strip()[len(SONG_COMMAND):].strip()
    m = re.match(r"^\[(.+?)\]\s*[-–—]\s*\[(.+?)\]$", body)
    if not m:  # 대괄호 없이: 'Jay-Z' 같은 이름이 깨지지 않게 공백 둘러싼 '-'를 먼저 본다
        m = re.match(r"^(.+?)\s+[-–—]\s+(.+)$", body) or re.match(r"^(.+?)[-–—](.+)$", body)
    if not m:
        return None
    artist, title = (s.strip().strip("[]").strip() for s in m.groups())
    return (artist, title) if artist and title else None


# 하루에게 디스전을 '요청'하는 채팅 (디스전 역사 이야기는 해당 안 됨)
DISS_REQUEST_RE = re.compile(
    r"(디스\s*(전|배틀)\s*(하자|해\s*줘|해줘|신청|붙|ㄱ|고)|디스\s*해\s*줘|맞\s*디스|(나|저)(를|랑|한테|하고)\s*디스|"
    r"(나|저)(랑|하고)\s*디스\s*(전|배틀))")


def _similar(a: str, b: str) -> float:
    A, B = bigrams(a), bigrams(b)
    return len(A & B) / max(1, min(len(A), len(B)))


class Brain:
    def __init__(self, root: str | Path = ".", test: bool = False, free: bool = False):
        """test=True: 테스트 모드. 기억·신청·로그가 하나도 저장되지 않고, 게임 화면 파일도 쓰지 않는다."""
        root = Path(root)
        self.cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8")) or {}
        self.persona = Persona(root / self.cfg.get("persona_dir", "persona"))
        self.retriever = Retriever(self.persona)
        self.test = test
        self._rap_cache: dict[str, dict] = {}
        self.db = MemoryDB(root / self.cfg.get("runtime_db", "runtime.db"), scratch=test)
        # free=True: config의 free_llm(무료 연습용 연결)을 쓴다
        if free and not self.cfg.get("free_llm"):
            raise ValueError("config.yaml에 free_llm 설정이 없어요.")
        self.free = free
        self.llm = LLM(self.cfg.get("free_llm" if free else "llm") or {})
        self.llm.on_usage = self.db.add_usage  # API를 쓸 때마다 사용량과 비용 기록
        self.music = MusicStore(self.db.conn, self.persona.dir / "artist_aliases.yaml")
        gcfg = self.cfg.get("games") or {}
        overlay = gcfg.get("overlay_file", "overlay/game.txt")
        self.games = GameManager(self.llm, self.persona, (root / overlay) if overlay and not test else None)

    def _rap_info(self, name: str) -> dict:
        """'○○이 하루보다 랩 잘해'의 ○○이 실제로 랩을 하는지 웹 검색 (같은 이름은 방송 중 한 번만 검색)."""
        if name not in self._rap_cache:
            try:
                self._rap_cache[name] = rap_check(self.llm, name)
            except Exception:  # dryrun, 검색 실패, 시간 초과 → 모른다고 하고 넘어간다 (방송은 멈추지 않는다)
                return {"result": "모름", "about": "", "sources": []}
        return self._rap_cache[name]

    def _rap_reply(self, viewer_name: str, chat: str, rap: dict, recall: Recall, flags: list[str], save: bool) -> Reply:
        lines: list[str] = []
        intro = ""
        for attempt in range(2):  # 금지어가 섞이면 한 번 다시 쓴다
            try:
                out = write_rap(self.llm, self.persona, viewer_name, chat, rap["kind"], rap["bars"])
            except LLMError as e:
                flags.append(f"AI오류:{e}")
                break
            bad = [w for w in self.persona.banned_words if norm(w) and any(norm(w) in norm(l) for l in out["lines"])]
            if not bad:
                lines, intro = out["lines"], out["intro"]
                break
            flags.append(f"작사 다시:금지어 {bad[0]}")
        text, display = "", ""
        if lines:
            flags.append(f"작사:{rap['kind']} {len(lines)}/{rap['bars']}마디")
            if len(lines) < rap["bars"]:
                flags.append("마디 수 부족")
            lyrics = "\n".join(lines)
            text = (intro + "\n" if intro else "") + lyrics
            display = f"🎤 {self.persona.identity.get('name', '')}의 {rap['kind']} ({len(lines)}마디)\n{lyrics}"
            if save:
                rid = self.db.add_rap(viewer_name, chat, rap["kind"], len(lines), lyrics)
                flags.append(f"가사 저장:#{rid}")
        reply = Reply(text=text, recall=recall, flags=flags, display=display)
        if save:
            reply.log_id = self.db.log(viewer_name, chat, text, recall.ids(), flags)
        return reply

    LYRIC_MARK = "[와닿은 구절]"

    def _lyric_info(self, chat: str, save: bool) -> dict:
        """'이 노래 가사 중에 어디가 와닿아?' → 전에 골라둔 게 있으면 그걸, 없으면 가사를 검색해서 하루가 직접 고른다.
        가사 원문은 저장하지 않는다. 하루가 고른 부분 설명과 이유만 음반 기억에 남긴다."""
        for r in self.music.find_in_chat(chat):
            for i in r.get("impressions", []):
                if i["lyrics_note"].startswith(self.LYRIC_MARK):
                    return {"result": "기억", "song": f"{r['artist']} - {i['track'] or r['title']}",
                            "note": i["lyrics_note"][len(self.LYRIC_MARK):].strip()}
        ident = self.persona.identity
        who = " ".join([ident.get("one_line", "")] + [str(x) for x in (ident.get("personality") or [])[:3]])
        context = "\n".join(f"{r['viewer']}: {r['chat']}" for r in self.db.recent(4))
        try:
            info = lyric_pick(self.llm, chat, context, ident.get("name", "스트리머"), who)
        except Exception:  # 무료 연결(검색 없음), 검색 실패, 시간 초과 → 확인 못 했다고 하고 넘어간다
            return {"result": "모름", "song": ""}
        if info["result"] == "찾음" and save and " - " in info["song"]:
            artist, title = (x.strip() for x in info["song"].split(" - ", 1))
            same = [r for r in self.music.search(title) if norm(r["title"]) == norm(title)
                    and norm(r["artist"]) == norm(artist)]
            rid = same[0]["id"] if same else self.music.add_manual(artist, title, kind="곡")
            self.music.add_impression(rid, title, "시청자가 물어봐서 가사를 보고 와닿는 부분을 골라봤다",
                                      lyrics_note=f"{self.LYRIC_MARK} {info['part']} — {info['why']}")
        return info

    # ---------- 스스로 점검 ----------
    def check(self, reply: str, recall: Recall) -> str | None:
        """문제가 있으면 무엇이 문제인지 돌려준다. 문제없으면 None."""
        if not reply.strip():
            return "답변이 비어 있다."
        low = norm(reply)
        for w in self.persona.banned_words:
            if norm(w) and norm(w) in low:
                return f"쓰면 안 되는 단어('{w}')가 들어갔다."
        for e in recall.examples:
            if e.get("good_reply") and _similar(reply, e["good_reply"]) > 0.6:
                return "참고 예시 문장을 거의 그대로 따라 했다. 예시는 판단 방식만 참고하고 새로운 말로 다시 해라."
        max_s = (self.persona.identity.get("reply_rules") or {}).get("max_sentences", 3)
        if len(re.findall(r"[.!?~…]+(?=\s|$)", reply)) > max_s + 2:
            return f"답변이 너무 길다. {max_s}문장 이내로 줄여라."
        return None

    @staticmethod
    def clean(text: str) -> str:
        name_prefix = re.compile(r"^\s*[\w가-힣]{1,10}\s*[:：]\s*")
        text = name_prefix.sub("", text.strip())
        return text.strip().strip('"“”').strip()

    @staticmethod
    def split_learning(text: str) -> tuple[str, dict[str, list[str]]]:
        """AI 답변에서 방송에 나가지 않는 메모를 떼어낸다. (대사, {'viewer': [], 'fact': [], 'content': []})"""
        tags = {"viewer": LEARN_VIEWER, "fact": LEARN_FACT, "content": LEARN_CONTENT}
        body, memo = [], {k: [] for k in tags}
        for line in text.splitlines():
            s = line.strip()
            for k, tag in tags.items():
                if s.startswith(tag):
                    v = s[len(tag):].strip()
                    memo[k] += [v] if v else []
                    break
            else:
                body.append(line)
        return "\n".join(body).strip(), memo

    def ignore_reason(self, chat: str, recall: Recall) -> str | None:
        """읽지 않고 넘길 채팅이면 이유를 돌려준다.

        topics의 response 칸: ignore = 읽지 않고 넘김 / must = 무슨 일이 있어도 답함 (자해·자살 등).
        must가 하나라도 걸리면 욕설이 섞여 있어도 반드시 답한다.
        """
        if any(t.get("response") == "must" for t in recall.topics):
            return None
        low = norm(chat)
        for w in self.persona.banned_words:
            if norm(w) and norm(w) in low:
                return "욕설/비하 단어"
        for t in recall.topics:
            if t.get("response") == "ignore":
                return f"주제 {t.get('id')}({t.get('topic')})"
        return None

    # ---------- 핵심 ----------
    # ---------- 구독 · 후원 (치지직 연결 프로그램이 부른다) ----------
    def fan_word(self) -> str:
        """시청자를 부르는 말. 팬네임이 정해지면 그걸 쓴다."""
        return (self.persona.identity.get("fan_name") or "").strip() or "팬분들"

    def on_subscribe(self, viewer_name: str) -> Reply:
        """구독 인사. 매번 같은 인사가 하루의 시그니처라서 AI를 부르지 않는다 (비용 0)."""
        text = f"하하이~ {viewer_name}님! 하루의 새로운 별이 되어줘서 고마워! 앞으로 잘 지내자!"
        reply = Reply(text=text, recall=Recall(), flags=["구독"])
        reply.log_id = self.db.log(viewer_name, "(구독)", text, [], reply.flags)
        return reply

    def on_donation(self, viewer_name: str, amount: int, message: str = "") -> Reply:
        """후원: '닉네임님 ○○치즈 감사합니다!' + 후원 메시지에 대한 대답."""
        head = f"{viewer_name}님 {amount:,}치즈 감사합니다!"
        if not message.strip():
            reply = Reply(text=head, recall=Recall(), flags=[f"후원:{amount}치즈"])
            reply.log_id = self.db.log(viewer_name, f"(후원 {amount}치즈)", head, [], reply.flags)
            return reply
        r = self.respond(viewer_name, message,
                         note=f"[후원] {amount:,}치즈 후원과 함께 온 메시지다. 감사 인사는 이미 했으니 다시 하지 말고 "
                              "메시지 내용에만 답한다. 후원 금액 때문에 태도를 바꾸지 않는다.")
        r.flags.insert(0, f"후원:{amount}치즈")
        r.text = f"{head} {r.text}".strip()  # 읽지 않고 넘기는 메시지(욕설 등)면 감사 인사만
        if r.log_id:
            self.db.conn.execute("UPDATE chat_log SET reply=?, flags=? WHERE id=?",
                                 (r.text, json.dumps(r.flags, ensure_ascii=False), r.log_id))
            self.db.conn.commit()
        return r

    def respond(self, viewer_name: str, chat: str, save: bool = True, note: str = "") -> Reply:
        viewer = self.db.touch_viewer(viewer_name) if save else {
            "name": viewer_name, "status": "chatting", "visits": 1, "notes": ""}
        recall = self.retriever.recall(chat)
        flags = [f"주제:{t['id']}({t.get('level')})" for t in recall.topics]

        skip = self.ignore_reason(chat, recall)
        if skip:  # 반응하면 더 하는 채팅: 읽지 않고, 배우지도 않고, 기록만 남긴다
            flags += [f"읽지 않고 넘김:{skip}", "학습 제외"]
            reply = Reply(text="", recall=recall, flags=flags)
            if save:
                reply.log_id = self.db.log(viewer_name, chat, "", recall.ids(), flags)
            return reply
        # 조심할 주제(정치, 의료 등)가 걸린 채팅에서는 아무것도 배우지 않는다
        can_learn = all(t.get("level") == "allowed" for t in recall.topics)

        # 게임: 명령(!체스, !끝말잇기 ...)이거나 진행 중인 게임에 대한 채팅이면 게임이 먼저 처리
        game = self.games.handle(viewer_name, chat)
        if game:
            flags += game.flags
            if game.silent or game.say is not None:
                text = "" if game.silent else game.say
                reply = Reply(text=text, recall=recall, flags=flags, display=game.display)
                if save:
                    reply.log_id = self.db.log(viewer_name, chat, text, recall.ids(), flags)
                return reply

        # 작사 부탁 ("16마디 써봐", "훅 써줘"): 하루가 자기 지식과 기억을 총동원해서 직접 가사를 쓴다
        rap = parse_rap_request(chat) if self.cfg.get("rap_writing", True) else None
        if rap and can_learn and not game:
            return self._rap_reply(viewer_name, chat, rap, recall, flags, save)

        static, system = build_system_parts(self.persona, recall, viewer,
                              self.db.viewer_recent_chats(viewer_name),
                              self.db.recent(self.cfg.get("stream_context", 6)))
        music = self.music.prompt_section(chat, self.persona.identity.get("name", "스트리머"))
        if music:
            system += "\n\n" + music
            flags.append("음반 떠올림")
        user_msg = build_user(viewer_name, chat)
        if note:
            user_msg += "\n" + note

        song = None
        if chat.strip().startswith(SONG_COMMAND):
            parsed = parse_song_request(chat)
            if parsed is None:
                flags.append("노래신청:형식오류")
                user_msg += (f"\n[알림] 노래 신청 명령인데 형식이 틀려서 저장되지 않았다. "
                             f"올바른 형식 '{SONG_FORMAT}'을 친절하게 알려줘.")
            else:
                artist, title = parsed
                info = self.db.add_song_request(viewer_name, artist, title) if save else \
                    {"id": None, "count": 1, "status": "waiting"}
                song = {"artist": artist, "title": title, **info}
                flags.append(f"노래신청:{artist} - {title} ({info['count']}번째)")
                extra = " 이미 커버를 올린 곡이다." if info["status"] == "done" else ""
                user_msg += (f"\n[알림] 노래 신청이 신청 목록에 저장됐다: {artist} - {title} "
                             f"(이 곡 누적 {info['count']}번째 신청).{extra} "
                             "아직 연습 중이라 라이브로는 부르지 않고, 커버해서 유튜브에 올리겠다는 마음으로 반응해. "
                             "가사는 읊지 마.")
        if game:
            user_msg += f"\n[게임] {game.note}\n(게임 진행 중에는 짧고 신나게. 판이나 정답을 지어내지 말고 위 설명대로만 말해.)"
        content_cmd = chat.strip().startswith(CONTENT_COMMAND)
        if content_cmd:
            want = chat.strip()[len(CONTENT_COMMAND):].strip()
            if not want:
                flags.append("콘텐츠요청:내용없음")
                user_msg += f"\n[알림] 콘텐츠 요청 명령인데 내용이 없다. '{CONTENT_COMMAND} 하고 싶은 것' 형식을 알려줘."
            else:
                cid = self.db.add_content_request(viewer_name, chat, want) if save else None
                flags.append(f"콘텐츠요청:#{cid} {want}")
                user_msg += (f"\n[알림] 콘텐츠 요청이 저장됐다: {want}. 지금 바로 하겠다고 약속하지 말고, "
                             "적어뒀으니 나중에 방송으로 준비해보겠다는 느낌으로 기뻐하며 답해.")
        if (self.cfg.get("live_search") or {}).get("lyrics", True) and not content_cmd and song is None \
                and is_lyric_ask(chat):
            li = self._lyric_info(chat, save)
            flags.append(f"가사 구절:{li.get('song') or '?'}={li['result']}")
            if li["result"] == "기억":
                user_msg += (f"\n[알림] {li['song']}의 가사 중 와닿는 부분은 전에 직접 골라둔 게 있다: {li['note']}. "
                             "같은 마음으로 짧게 이야기한다. 가사를 길게 읊지 않는다.")
            elif li["result"] == "찾음":
                quote = f" 짧은 인용: '{li['quote']}'." if li.get("quote") else ""
                user_msg += (f"\n[알림] {li['song']}의 가사를 직접 확인하고, 하루가 가장 와닿는 부분을 골랐다: "
                             f"{li['part']}.{quote} 와닿는 이유(하루의 해석): {li['why']} "
                             "이걸 하루의 말투로 짧게 이야기한다. 인용은 위의 짧은 인용만 쓰고 가사를 더 읊지 않는다.")
            elif li["result"] == "노래모름":
                user_msg += "\n[알림] 어떤 노래를 말하는지 확실하지 않다. 가수와 노래 제목을 다시 물어본다."
            else:
                user_msg += ("\n[알림] 그 노래 가사를 지금은 확인하지 못했다. 가사를 지어내거나 아는 척하지 말고, "
                             "가사를 제대로 다시 보고 와서 꼭 이야기해 주겠다고 한다.")
        rival = rap_compare_name(chat) if (self.cfg.get("live_search") or {}).get("rap_compare", True) else None
        if rival:
            info = self._rap_info(rival)
            flags.append(f"랩 비교 검색:{rival}={info['result']}")
            if info["result"] == "있음":
                user_msg += (f"\n[알림] 검색해보니 {rival}님은 실제로 랩을 한다 ({info['about'] or '랩 콘텐츠가 있음'}). "
                             f"질투하지 않고 {rival}님 랩이 정말 잘해서 놀랐다고 인정하고, 하루도 더 열심히 노력하겠다고 말한다. "
                             "검색 내용을 길게 읊지 않는다.")
            elif info["result"] == "없음":
                user_msg += (f"\n[알림] 검색해보니 {rival}님이 랩을 하는 영상이나 콘텐츠는 찾지 못했다. "
                             f"'{rival}님이 랩도 하시는구나! 랩 하는 영상 나도 보고 싶다!'는 느낌으로 반응하고, 하루도 열심히 노력하겠다고 한다.")
            else:
                user_msg += (f"\n[알림] {rival}님이 랩을 하는지는 확인하지 못했다. 아는 척하지 말고, "
                             f"{rival}님 랩 궁금하다며 하루도 더 열심히 노력하겠다고 말한다.")
        if DISS_REQUEST_RE.search(chat):
            did = self.db.add_diss_request(viewer_name, chat) if save else None
            flags.append(f"디스전 신청 접수:#{did}")
            user_msg += ("\n[알림] 디스전 신청이 접수됐다. 하루는 혼자 판단해서 디스하지 않는다. "
                         "신청은 받아뒀고 아델리아의 확인을 거쳐야 한다는 느낌으로 귀엽게 답하고, "
                         "지금 이 자리에서는 절대 디스하지 않는다.")
        # 스스로 웹 검색: 금지·조심 주제가 아니고, 다른 기능(게임·신청·가사·랩 비교·디스)이 처리 중이 아닐 때만.
        # 검색할지는 하루(모델)가 채팅을 보고 스스로 정한다. 검색을 안 하면 검색 요금은 0원.
        tools = None
        ls = self.cfg.get("live_search") or {}
        other = bool(game or song or content_cmd or rival or DISS_REQUEST_RE.search(chat)
                     or any(f.startswith("가사 구절:") for f in flags))
        if ls.get("general", True) and self.llm.provider == "anthropic" and can_learn and not other:
            tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": int(ls.get("general_max_uses", 1))}]
            user_msg += ("\n[검색] 필요하면 웹 검색을 쓸 수 있다. 레시피, 방법, 날짜, 장소, 사실 정보처럼 정확한 답이 필요한데 "
                         "확실히 모를 때만 쓴다. 인사, 잡담, 감정, 하루 자신이나 아델리아에 대한 질문에는 검색하지 않는다. "
                         "찾은 내용은 핵심만 골라 하루 말투로 짧게 말한다 (레시피라면 주재료 몇 가지와 순서를 한두 문장으로). "
                         "사이트 이름이나 주소는 읊지 않고, '찾아보니~'처럼 자연스럽게 말한다. 확실하지 않으면 지어내지 않는다.")
        messages = [{"role": "user", "content": user_msg}]

        text, memo = "", {"viewer": [], "fact": [], "content": []}
        for attempt in range(2):  # 스스로 점검해서 문제가 있으면 한 번 다시 생각한다
            try:
                raw = self.llm.generate([static, system], messages, tools=tools)
            except LLMError as e:
                flags.append(f"AI오류:{e}")
                break
            if self.llm.last_searches:
                flags.append(f"웹 검색:{self.llm.last_searches}번")
                tools = None  # 다시 생각할 때는 검색을 또 하지 않는다 (방금 답에 찾은 내용이 들어 있음)
            body, d_memo = self.split_learning(raw)
            draft = self.clean(body)
            problem = None if self.llm.provider == "dryrun" else self.check(draft, recall)
            if problem is None:
                text, memo = draft, d_memo
                break
            flags.append(f"다시생각:{problem}")
            messages += [{"role": "assistant", "content": draft},
                         {"role": "user", "content": f"[점검] 방금 답변은 방송에 내보낼 수 없어. 이유: {problem} "
                                                     "같은 채팅에 대한 답을 처음부터 다시 생각해서 말해줘."}]
        if not text:
            flags.append("이번 채팅은 답하지 않고 넘어감")

        # 시청자에게 배우기: 개인에 대한 건 바로 기억, 세상 지식은 운영자 승인 대기
        if content_cmd:  # 명령으로 이미 저장했으니 AI 메모와 중복 저장하지 않는다
            memo["content"] = []
        if text and any(memo.values()):
            if not can_learn:
                flags.append("학습 제외")
            elif save:
                for n in memo["viewer"]:
                    self.db.add_viewer_note(viewer_name, n)
                    flags.append(f"시청자 기억:{n}")
                for f in memo["fact"]:
                    self.db.add_candidate(viewer_name, chat, f)
                    flags.append(f"배울 것 후보:{f}")
                for c in memo["content"]:
                    cid = self.db.add_content_request(viewer_name, chat, c)
                    flags.append(f"콘텐츠요청:#{cid} {c}")

        reply = Reply(text=text, recall=recall, flags=flags, song=song,
                      display=game.display if game else "")
        if save:
            reply.log_id = self.db.log(viewer_name, chat, text, recall.ids(), flags)
        return reply
