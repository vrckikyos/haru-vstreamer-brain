"""채팅으로 시청자와 같이 하는 게임: 끝말잇기, 초성퀴즈, 힙합퀴즈, 밸런스 게임, 스무고개.

각 게임은 start()로 시작하고, 채팅마다 on_chat()이 불린다.
on_chat()이 None을 돌려주면 '게임과 상관없는 채팅'이라 평소처럼 대화한다.
"""
from __future__ import annotations

import random
import re

from .base import GameResult, chosung, dueum, is_hangul, norm


class ChatGame:
    name = ""
    commands: dict[str, str] = {}

    def __init__(self, data: dict, llm):
        self.data, self.llm = data, llm
        self.scores: dict[str, int] = {}

    def score_board(self) -> str:
        if not self.scores:
            return "점수: 아직 없음"
        top = sorted(self.scores.items(), key=lambda x: -x[1])[:5]
        return "점수: " + ", ".join(f"{v} {p}점" for v, p in top)

    def help(self) -> str:
        return " / ".join(f"{k} {v}" for k, v in self.commands.items())


# ------------------------------------------------------------------ 끝말잇기
class WordChain(ChatGame):
    name = "끝말잇기"
    commands = {"(단어)": "이어서 말하기", "!게임끝": "그만하기"}

    def start(self, viewer: str) -> GameResult:
        self.used: list[str] = []
        words = self.data["words"]
        # 시작 단어는 이어갈 단어가 있는 것으로 (첫 판부터 막히지 않게)
        ok = [w for w in words if any(x[0] in dueum(w[-1]) and x != w for x in words)]
        first = random.choice(ok or words)
        self.used.append(first)
        return GameResult(note=f"끝말잇기를 시작했다. 하루가 먼저 '{first}'를 말한다. 다음 사람은 '{first[-1]}'(으)로 시작해야 한다.",
                          display=self._display())

    def _need(self) -> set[str]:
        return dueum(self.used[-1][-1])

    def _display(self) -> str:
        need = "/".join(sorted(self._need()))
        return f"[끝말잇기] {' → '.join(self.used[-6:])}\n다음 글자: {need}  ({len(self.used)}개째)\n{self.score_board()}"

    def on_chat(self, viewer: str, chat: str) -> GameResult | None:
        word = chat.strip()
        if not (2 <= len(word) <= 8 and all(is_hangul(c) for c in word)):
            return None  # 한글 단어 한 개가 아니면 평소 대화
        if word[0] not in self._need():
            return None
        if word in self.used:
            return GameResult(note=f"{viewer}가 '{word}'를 말했지만 이미 나온 단어다. 귀엽게 다시 해보라고 한다.",
                              display=self._display(), flags=["끝말잇기:중복"])
        self.used.append(word)
        self.scores[viewer] = self.scores.get(viewer, 0) + 1
        mine = self._my_word()
        if not mine:
            return GameResult(note=f"{viewer}가 '{word}'를 말했다. 하루는 '{word[-1]}'(으)로 시작하는 단어가 떠오르지 않아서 졌다! "
                                   f"'하루가 져버렸네… 다음번엔 꼭 이길 거야!'라는 느낌으로 패배를 인정하고 {viewer}를 칭찬한다.",
                              display=self._display() + "\n🏆 하루 패배!", ended=True, flags=["끝말잇기:하루 패배"])
        self.used.append(mine)
        return GameResult(note=f"{viewer}가 '{word}'를 말했다. 하루는 이어서 '{mine}'라고 한다. 이 단어를 꼭 말하고, "
                               f"다음은 '{mine[-1]}'(으)로 시작해야 한다고 알려준다.",
                          display=self._display(), flags=[f"끝말잇기:{word}→{mine}"])

    def _my_word(self) -> str:
        need = self._need()
        if self.llm.provider != "dryrun":
            try:
                out = self.llm.generate(
                    "끝말잇기 중이다. 조건에 맞는 한국어 명사 하나만 답한다. 다른 말은 쓰지 않는다.",
                    [{"role": "user", "content": f"'{'/'.join(sorted(need))}'(으)로 시작하는 2~4글자 명사. "
                                                 f"이미 나온 단어 금지: {', '.join(self.used)}"}], purpose="게임")
                w = re.sub(r"[^가-힣]", "", out.split()[0] if out.split() else "")
                if 2 <= len(w) <= 4 and w[0] in need and w not in self.used:
                    return w
            except Exception:
                pass
        pool = [w for w in self.data["words"] if w[0] in need and w not in self.used]
        return random.choice(pool) if pool else ""


# ------------------------------------------------------------------ 초성퀴즈
class ChosungQuiz(ChatGame):
    name = "초성퀴즈"
    commands = {"(정답)": "맞히기", "!힌트": "힌트 보기", "!패스": "다음 문제", "!게임끝": "그만하기"}

    def start(self, viewer: str) -> GameResult:
        self.pool = random.sample(self.data["words"], len(self.data["words"]))
        self.count = 0
        return self._next("초성퀴즈를 시작했다! ")

    def _next(self, prefix: str = "") -> GameResult:
        if not self.pool:
            return GameResult(note=f"{prefix}준비한 문제를 다 냈다. 초성퀴즈를 마무리한다. {self.score_board()}",
                              display=f"[초성퀴즈] 끝!\n{self.score_board()}", ended=True)
        self.cur = self.pool.pop()
        self.count += 1
        self.hint_used = False
        return GameResult(note=f"{prefix}{self.count}번 문제를 냈다. 분야는 '{self.cur['category']}'. 정답은 절대 말하지 않는다. "
                               "초성은 화면에 나와 있으니 읽어주지 않아도 된다.",
                          display=self._display())

    def _display(self) -> str:
        hint = f"\n힌트: {self.cur['hint']}" if self.hint_used else ""
        return f"[초성퀴즈 {self.count}번] {chosung(self.cur['answer'])}  ({self.cur['category']}){hint}\n{self.score_board()}"

    def on_chat(self, viewer: str, chat: str) -> GameResult | None:
        c = chat.strip()
        if c == "!힌트":
            self.hint_used = True
            return GameResult(note="시청자가 힌트를 원해서 화면에 힌트를 띄웠다. 정답은 말하지 않고 응원한다.",
                              display=self._display())
        if c == "!패스":
            ans = self.cur["answer"]
            r = self._next(f"아무도 못 맞혀서 넘어간다. 정답은 '{ans}'였다. ")
            return r
        if norm(self.cur["answer"]) in norm(c):
            self.scores[viewer] = self.scores.get(viewer, 0) + 1
            ans = self.cur["answer"]
            return self._next(f"{viewer}가 정답 '{ans}'를 맞혔다! 크게 칭찬한다. 바로 다음 문제로 넘어간다. ")
        if len(norm(c)) <= 8 and all(is_hangul(ch) for ch in norm(c)) and norm(c):
            return GameResult(silent=True, flags=["초성퀴즈:오답"])  # 짧은 한글 오답은 조용히 넘김
        return None


# ------------------------------------------------------------------ 힙합퀴즈
class HiphopQuiz(ChatGame):
    name = "힙합퀴즈"
    commands = {"(정답)": "맞히기", "!패스": "다음 문제", "!게임끝": "그만하기"}

    def start(self, viewer: str) -> GameResult:
        self.pool = random.sample(self.data["questions"], len(self.data["questions"]))
        self.count = 0
        return self._next("하루의 힙합퀴즈를 시작했다! ")

    def _next(self, prefix: str = "") -> GameResult:
        if not self.pool:
            return GameResult(note=f"{prefix}준비한 문제를 다 냈다. 힙합퀴즈를 마무리한다. {self.score_board()}",
                              display=f"[힙합퀴즈] 끝!\n{self.score_board()}", ended=True)
        self.cur = self.pool.pop()
        self.count += 1
        return GameResult(note=f"{prefix}{self.count}번 문제를 낸다. 문제를 하루 말투로 읽어준다: \"{self.cur['q']}\" 정답은 절대 말하지 않는다.",
                          display=f"[힙합퀴즈 {self.count}번] {self.cur['q']}\n{self.score_board()}")

    def _answers(self) -> list[str]:
        return [norm(a) for a in [str(self.cur["answer"]), *map(str, self.cur.get("also") or [])] if norm(a)]

    def on_chat(self, viewer: str, chat: str) -> GameResult | None:
        c = chat.strip()
        if c == "!패스":
            return self._next(f"아무도 못 맞혀서 넘어간다. 정답은 '{self.cur['answer']}'. 설명 재료: {self.cur.get('explain', '')} ")
        n = norm(c)
        if any(a == n or (len(a) >= 3 and a in n) for a in self._answers()):
            self.scores[viewer] = self.scores.get(viewer, 0) + 1
            return self._next(f"{viewer}가 정답 '{self.cur['answer']}'를 맞혔다! 칭찬하고, 이 설명을 하루 말로 짧게 덧붙인다: "
                              f"{self.cur.get('explain', '')} 그다음 ")
        return None


# ------------------------------------------------------------------ 밸런스 게임
class Balance(ChatGame):
    name = "밸런스게임"
    commands = {"1 / 2": "투표", "!결과": "마감하고 결과 보기", "!다음": "다음 질문", "!게임끝": "그만하기"}

    def start(self, viewer: str) -> GameResult:
        self.pool = random.sample(self.data["questions"], len(self.data["questions"]))
        return self._next("밸런스 게임을 시작했다! ")

    def _next(self, prefix: str = "") -> GameResult:
        if not self.pool:
            return GameResult(note=f"{prefix}준비한 질문을 다 했다. 밸런스 게임을 마무리한다.",
                              display="[밸런스 게임] 끝!", ended=True)
        self.cur = self.pool.pop()
        self.votes: dict[str, str] = {}
        return GameResult(note=f"{prefix}질문: '{self.cur[0]}' vs '{self.cur[1]}'. 하루 말투로 두 가지를 소개하고 1이나 2로 투표해 달라고 한다. "
                               "하루의 선택은 아직 말하지 않는다.", display=self._display())

    def _display(self) -> str:
        a = sum(1 for v in self.votes.values() if v == "1")
        b = len(self.votes) - a
        return f"[밸런스 게임] 1️⃣ {self.cur[0]}  vs  2️⃣ {self.cur[1]}\n투표: 1번 {a}표 / 2번 {b}표 (채팅에 1 또는 2)"

    def on_chat(self, viewer: str, chat: str) -> GameResult | None:
        c = chat.strip().upper()
        if c in ("1", "2", "A", "B", "1번", "2번"):
            self.votes[viewer] = "1" if c in ("1", "A", "1번") else "2"
            return GameResult(silent=True, display=self._display(), flags=["밸런스:투표"])
        if c == "!결과":
            a = sum(1 for v in self.votes.values() if v == "1")
            b = len(self.votes) - a
            return GameResult(note=f"투표 결과: '{self.cur[0]}' {a}표, '{self.cur[1]}' {b}표. 결과에 반응하고, "
                                   "하루라면 어느 쪽인지 이유와 함께 말한다. 다음 질문은 '!다음'이라고 알려준다.",
                              display=self._display() + "\n(투표 마감)")
        if c == "!다음":
            return self._next()
        return None


# ------------------------------------------------------------------ 스무고개
class TwentyQ(ChatGame):
    name = "스무고개"
    commands = {"(질문)?": "예/아니오 질문", "정답은 ○○": "맞히기", "!포기": "정답 보기", "!게임끝": "그만하기"}

    def start(self, viewer: str) -> GameResult:
        self.cur = random.choice(self.data["answers"])
        self.asked = 0
        return GameResult(note=f"스무고개를 시작했다. 하루가 '{self.cur['category']}' 하나를 몰래 골랐다 (정답은 절대 말하지 않는다). "
                               "예/아니오로 답할 수 있는 질문을 하라고 한다.", display=self._display())

    def _display(self) -> str:
        return f"[스무고개] 분야: {self.cur['category']}  ·  질문 {self.asked}/20\n정답을 알면 '정답은 ○○'"

    def on_chat(self, viewer: str, chat: str) -> GameResult | None:
        c = chat.strip()
        ans = self.cur["answer"]
        if c == "!포기":
            return GameResult(note=f"시청자들이 포기했다. 정답은 '{ans}'였다고 밝히며 귀엽게 으쓱한다.",
                              display=f"[스무고개] 정답: {ans}", ended=True)
        if norm(ans) in norm(c):
            self.scores[viewer] = self.scores.get(viewer, 0) + 1
            return GameResult(note=f"{viewer}가 질문 {self.asked}개 만에 정답 '{ans}'를 맞혔다! 크게 칭찬한다.",
                              display=f"[스무고개] 🎉 {viewer} 정답! ({ans})", ended=True)
        if not (c.endswith("?") or re.search(r"(야|니|나요|까|가요|냐|임|이야|예요)\??$", c)):
            return None
        self.asked += 1
        verdict = self._judge(c, ans)
        if self.asked >= 20:
            return GameResult(note=f"20번째 질문 '{c}'의 답은 '{verdict}'. 질문을 다 써서 하루가 이겼다! 정답 '{ans}'를 밝히고 '야호! 내가 이겼어! 또 덤벼볼래?!'라는 느낌으로 기뻐한다.",
                              display=f"[스무고개] 하루 승리! 정답: {ans}", ended=True)
        return GameResult(note=f"{viewer}의 질문 '{c}'에 대한 답은 '{verdict}'다. 정답은 말하지 않고 이 판정만 하루 말투로 짧게 답한다.",
                          display=self._display(), flags=[f"스무고개:{verdict}"])

    def _judge(self, question: str, answer: str) -> str:
        if self.llm.provider == "dryrun":
            return "모르겠어"
        try:
            out = self.llm.generate("스무고개 심판이다. 정답에 대해 질문이 맞으면 '예', 아니면 '아니오', 애매하면 '애매해'로만 답한다.",
                                    [{"role": "user", "content": f"정답: {answer}\n질문: {question}"}], purpose="게임")
        except Exception:
            return "모르겠어"
        for w in ("아니오", "애매해", "예"):
            if w in out:
                return w
        return "애매해"


CHAT_GAMES = {"끝말잇기": (WordChain, "words.yaml"), "초성퀴즈": (ChosungQuiz, "chosung.yaml"),
              "힙합퀴즈": (HiphopQuiz, "quiz.yaml"), "밸런스": (Balance, "balance.yaml"),
              "스무고개": (TwentyQ, "twenty.yaml")}
