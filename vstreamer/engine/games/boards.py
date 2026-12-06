"""보드게임: 체스, 오목, 바둑(9줄), 장기 — 시청자 한 명(도전자)이 채팅으로 두고, 하루가 상대한다.

규칙(합법 수, 승패)은 코드가 정확하게 처리하고,
하루의 수는 '규칙으로 분석한 후보' 중에서 하루(AI)가 직접 골라 한마디와 함께 둔다.
채팅: '!수 e4' (체스), '!수 H8' (오목), '!수 D4' / '!패스' (바둑), '!수 b9c7' (장기), '!기권', '!보드'
"""
from __future__ import annotations

import random
import re

from .base import GameResult, pick_with_ai


class BoardGame:
    name = ""
    how = ""

    def __init__(self, llm, persona_line: str):
        self.llm, self.persona_line = llm, persona_line
        self.challenger = ""
        self.last = ""

    # --- 게임마다 채우는 부분 ---
    def render(self) -> str: ...
    def human_move(self, text: str) -> str | None: ...      # 잘못된 수면 이유를 돌려준다
    def candidates(self) -> list[str]: ...                   # 하루의 후보 수 (좋은 순)
    def ai_move(self, move: str) -> None: ...
    def winner(self) -> str | None: ...                      # 'human' / 'haru' / 'draw' / None

    # --- 공통 흐름 ---
    def display(self, extra: str = "") -> str:
        head = f"[{self.name}] {self.challenger} vs 하루" + (f"  ·  마지막 수: {self.last}" if self.last else "")
        return f"{head}\n{self.render()}\n{self.how}" + (f"\n{extra}" if extra else "")

    def start(self, viewer: str) -> GameResult:
        self.challenger = viewer
        return GameResult(note=f"{viewer}가 하루에게 {self.name} 대결을 신청해서 시작했다! {viewer}가 먼저 둔다. "
                               f"두는 방법: {self.how}. 신나게 도전을 받아준다.", display=self.display())

    def end_text(self, w: str) -> str:
        return {"human": f"{self.challenger}의 승리! 하루가 졌다. '하루가 져버렸네… 좀 더 노력해서 다음번엔 꼭 이길 거야!'라는 느낌으로 "
                         f"분해도 깔끔하게 인정하고 {self.challenger}를 칭찬한다.",
                "haru": f"하루의 승리! '야호! 내가 이겼어! 어때, 또 하루한테 덤벼볼래?!'라는 느낌으로 신나게 기뻐하되 "
                        f"{self.challenger}를 깎아내리지 않는다.",
                "draw": "무승부로 끝났다. 좋은 승부였다고 말한다."}.get(w, "")

    def on_chat(self, viewer: str, chat: str) -> GameResult | None:
        c = chat.strip()
        if c == "!보드":
            return GameResult(note="시청자가 판을 보여달라고 해서 화면에 띄웠다. 짧게 말한다.", display=self.display())
        if viewer != self.challenger:
            return None  # 도전자가 아닌 시청자의 채팅은 평소 대화 (훈수는 환영)
        if c == "!기권":
            return GameResult(note=f"{viewer}가 기권했다. 하루의 승리지만 잘난 척하지 않고 좋은 승부였다고 말한다.",
                              display=self.display("🏳 기권"), ended=True)
        m = re.match(r"^!(수|패스)\s*(.*)$", c)
        if not m:
            return None
        text = "패스" if m.group(1) == "패스" else m.group(2).strip()
        err = self.human_move(text)
        if err:
            return GameResult(note=f"{viewer}의 수 '{text}'는 둘 수 없다: {err}. 귀엽게 다시 두라고 알려준다.",
                              display=self.display(f"⚠ {err}"), flags=[f"{self.name}:잘못된 수"])
        human = self.last
        w = self.winner()
        if w:
            return GameResult(note=f"{viewer}가 {human}를 뒀다. {self.end_text(w)}", display=self.display(f"🏁 {w}"),
                              ended=True, flags=[f"{self.name}:끝"])
        cands = self.candidates()
        move, talk = pick_with_ai(self.llm, self.persona_line, self.name, self.render(), cands)
        self.ai_move(move)
        self.last = f"{human} / 하루 {move}"
        w = self.winner()
        if w:
            return GameResult(note=f"{viewer}가 {human}, 하루가 {move}를 뒀다. {self.end_text(w)}",
                              display=self.display(f"🏁 {w}"), ended=True, flags=[f"{self.name}:끝"])
        return GameResult(say=talk or None,
                          note=f"{viewer}가 {human}를 두자 하루는 {move}를 뒀다. 이 수를 말하며 짧게 반응한다.",
                          display=self.display(), flags=[f"{self.name}:{human}→{move}"])


# ================================================================== 체스
class Chess(BoardGame):
    name = "체스"
    how = "!수 e4 / !수 Nf3 / !수 e2e4  ·  !기권  ·  !보드"
    VAL = {1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 0}

    def __init__(self, llm, persona_line):
        super().__init__(llm, persona_line)
        import chess
        self.chess = chess
        self.board = chess.Board()

    def render(self) -> str:
        rows = []
        for r in range(7, -1, -1):
            cells = []
            for f in range(8):
                p = self.board.piece_at(self.chess.square(f, r))
                cells.append(p.symbol() if p else ".")
            rows.append(f"{r + 1} " + " ".join(cells))
        rows.append("  a b c d e f g h   (대문자: 도전자 백 / 소문자: 하루 흑)")
        return "\n".join(rows)

    def human_move(self, text: str) -> str | None:
        b = self.board
        try:
            mv = b.parse_san(text)
        except ValueError:
            try:
                mv = b.parse_uci(text.lower())
                if mv not in b.legal_moves:
                    raise ValueError
            except ValueError:
                return "규칙상 둘 수 없는 수예요"
        self.last = b.san(mv)
        b.push(mv)
        return None

    def candidates(self) -> list[str]:
        b, ch = self.board, self.chess
        scored = []
        for mv in b.legal_moves:
            s = random.random() * 0.3
            cap = b.piece_at(mv.to_square)
            mover = b.piece_at(mv.from_square)
            if cap:
                s += self.VAL[cap.piece_type] * 10 - self.VAL[mover.piece_type]
            if b.is_en_passant(mv):
                s += 10
            if mv.promotion:
                s += 80
            if b.gives_check(mv):
                s += 3
            b.push(mv)
            if b.is_checkmate():
                s += 10000
            if b.is_attacked_by(ch.WHITE, mv.to_square) and not b.is_attacked_by(ch.BLACK, mv.to_square):
                s -= self.VAL[mover.piece_type] * 8
            b.pop()
            scored.append((s, b.san(mv)))
        scored.sort(reverse=True)
        return [m for _s, m in scored[:10]]

    def ai_move(self, move: str) -> None:
        self.board.push_san(move)

    def winner(self) -> str | None:
        o = self.board.outcome()
        if not o:
            return None
        if o.winner is None:
            return "draw"
        return "human" if o.winner == self.chess.WHITE else "haru"


# ================================================================== 오목 (15줄, 다섯 개 이상이면 승리)
class Omok(BoardGame):
    name = "오목"
    how = "!수 H8 (가로 A~O, 세로 1~15)  ·  !기권  ·  !보드"
    N = 15
    COLS = "ABCDEFGHIJKLMNO"

    def __init__(self, llm, persona_line):
        super().__init__(llm, persona_line)
        self.g = [[0] * self.N for _ in range(self.N)]  # 1: 도전자(흑) 2: 하루(백)
        self.win = None

    def render(self) -> str:
        mark = {0: "·", 1: "●", 2: "○"}
        rows = [f"{self.N - r:>2} " + " ".join(mark[self.g[r][c]] for c in range(self.N)) for r in range(self.N)]
        rows.append("   " + " ".join(self.COLS) + "   (● 도전자 / ○ 하루)")
        return "\n".join(rows)

    def _pos(self, text: str):
        m = re.match(r"^([A-Oa-o])\s*(\d{1,2})$", text.strip())
        if not m:
            return None
        c, n = self.COLS.index(m.group(1).upper()), int(m.group(2))
        return (self.N - n, c) if 1 <= n <= self.N else None

    def _name(self, r, c) -> str:
        return f"{self.COLS[c]}{self.N - r}"

    def _line(self, r, c, who, dr, dc) -> tuple[int, int]:
        """(r,c)에 who가 있다고 칠 때 이 방향의 연속 개수와 열린 끝 수."""
        n, opens = 1, 0
        for s in (1, -1):
            rr, cc = r + dr * s, c + dc * s
            while 0 <= rr < self.N and 0 <= cc < self.N and self.g[rr][cc] == who:
                n += 1
                rr, cc = rr + dr * s, cc + dc * s
            if 0 <= rr < self.N and 0 <= cc < self.N and self.g[rr][cc] == 0:
                opens += 1
        return n, opens

    def _place(self, r, c, who) -> None:
        self.g[r][c] = who
        if any(self._line(r, c, who, dr, dc)[0] >= 5 for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1))):
            self.win = who

    def human_move(self, text: str) -> str | None:
        p = self._pos(text)
        if not p:
            return "자리 표기가 틀렸어요 (예: H8)"
        if self.g[p[0]][p[1]]:
            return "이미 돌이 있는 자리예요"
        self._place(*p, 1)
        self.last = self._name(*p)
        return None

    def _value(self, r, c, who) -> int:
        table = {(5, 0): 100000, (5, 1): 100000, (5, 2): 100000, (4, 2): 10000, (4, 1): 1000,
                 (3, 2): 1000, (3, 1): 100, (2, 2): 100, (2, 1): 10, (1, 2): 1}
        s = 0
        for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
            n, o = self._line(r, c, who, dr, dc)
            s += table.get((min(n, 5), o), 0)
        return s

    def candidates(self) -> list[str]:
        cells = set()
        for r in range(self.N):
            for c in range(self.N):
                if self.g[r][c]:
                    for dr in range(-2, 3):
                        for dc in range(-2, 3):
                            rr, cc = r + dr, c + dc
                            if 0 <= rr < self.N and 0 <= cc < self.N and not self.g[rr][cc]:
                                cells.add((rr, cc))
        if not cells:
            cells = {(7, 7)}
        scored = sorted(((self._value(r, c, 2) + self._value(r, c, 1) * 0.9 + random.random(), r, c) for r, c in cells),
                        reverse=True)
        return [self._name(r, c) for _s, r, c in scored[:6]]

    def ai_move(self, move: str) -> None:
        self._place(*self._pos(move), 2)

    def winner(self) -> str | None:
        if self.win:
            return "human" if self.win == 1 else "haru"
        if all(all(row) for row in self.g):
            return "draw"
        return None


# ================================================================== 바둑 (9줄, 덤 6.5, 계가는 집+돌)
class Baduk(BoardGame):
    name = "바둑"
    how = "!수 D4 (가로 A~J, I 없음 / 세로 1~9)  ·  !패스  ·  !기권  ·  !보드  (둘 다 패스하면 계가)"
    N = 9
    COLS = "ABCDEFGHJ"
    KOMI = 6.5

    def __init__(self, llm, persona_line):
        super().__init__(llm, persona_line)
        self.g = [[0] * self.N for _ in range(self.N)]  # 1: 도전자(흑) 2: 하루(백)
        self.prev = None
        self.passes = 0
        self.caps = {1: 0, 2: 0}
        self.final = None

    def render(self) -> str:
        mark = {0: "·", 1: "●", 2: "○"}
        rows = [f"{self.N - r} " + " ".join(mark[self.g[r][c]] for c in range(self.N)) for r in range(self.N)]
        rows.append("  " + " ".join(self.COLS) + f"   (● 도전자 / ○ 하루, 따낸 돌 ●{self.caps[1]} ○{self.caps[2]})")
        return "\n".join(rows)

    def _pos(self, text: str):
        m = re.match(r"^([A-HJa-hj])\s*(\d)$", text.strip())
        if not m:
            return None
        c, n = self.COLS.index(m.group(1).upper()), int(m.group(2))
        return (self.N - n, c) if 1 <= n <= self.N else None

    def _name(self, r, c) -> str:
        return f"{self.COLS[c]}{self.N - r}"

    def _nb(self, r, c):
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if 0 <= r + dr < self.N and 0 <= c + dc < self.N:
                yield r + dr, c + dc

    def _group(self, g, r, c):
        color, stones, libs, stack = g[r][c], {(r, c)}, set(), [(r, c)]
        while stack:
            p = stack.pop()
            for q in self._nb(*p):
                if g[q[0]][q[1]] == 0:
                    libs.add(q)
                elif g[q[0]][q[1]] == color and q not in stones:
                    stones.add(q)
                    stack.append(q)
        return stones, libs

    def _try(self, r, c, who):
        """둔 결과 판과 따낸 돌 수를 돌려준다. 둘 수 없으면 (None, 이유)."""
        if self.g[r][c]:
            return None, "이미 돌이 있는 자리예요"
        g = [row[:] for row in self.g]
        g[r][c] = who
        captured = 0
        for q in self._nb(r, c):
            if g[q[0]][q[1]] == 3 - who:
                stones, libs = self._group(g, *q)
                if not libs:
                    for s in stones:
                        g[s[0]][s[1]] = 0
                    captured += len(stones)
        if not self._group(g, r, c)[1]:
            return None, "자충수(스스로 잡히는 수)는 둘 수 없어요"
        if self.prev is not None and g == self.prev:
            return None, "패 — 바로 다시 따낼 수 없어요. 다른 곳에 한 번 두고 오세요"
        return g, captured

    def _play(self, r, c, who) -> str | None:
        g, cap = self._try(r, c, who)
        if g is None:
            return cap
        self.prev = [row[:] for row in self.g]
        self.g = g
        self.caps[who] += cap
        self.passes = 0
        return None

    def _pass(self) -> None:
        self.passes += 1
        if self.passes >= 2:
            self.final = self._score()

    def _score(self) -> dict:
        score = {1: 0.0, 2: self.KOMI}
        seen = set()
        for r in range(self.N):
            for c in range(self.N):
                v = self.g[r][c]
                if v:
                    score[v] += 1
                elif (r, c) not in seen:
                    region, border, stack = {(r, c)}, set(), [(r, c)]
                    while stack:
                        p = stack.pop()
                        for q in self._nb(*p):
                            if self.g[q[0]][q[1]] == 0 and q not in region:
                                region.add(q)
                                stack.append(q)
                            elif self.g[q[0]][q[1]]:
                                border.add(self.g[q[0]][q[1]])
                    seen |= region
                    if len(border) == 1:
                        score[border.pop()] += len(region)
        return score

    def human_move(self, text: str) -> str | None:
        if text in ("패스", "pass"):
            self._pass()
            self.last = "패스"
            return None
        p = self._pos(text)
        if not p:
            return "자리 표기가 틀렸어요 (예: D4, I는 없어요)"
        err = self._play(*p, 1)
        if err:
            return err
        self.last = self._name(*p)
        return None

    def candidates(self) -> list[str]:
        scored = []
        for r in range(self.N):
            for c in range(self.N):
                if self.g[r][c]:
                    continue
                nbs = [self.g[q[0]][q[1]] for q in self._nb(r, c)]
                if nbs and all(v == 2 for v in nbs):
                    continue  # 내 집(눈) 메우기는 하지 않는다
                g, cap = self._try(r, c, 2)
                if g is None:
                    continue
                s = cap * 10 + random.random()
                my_libs = len(self._group(g, r, c)[1])
                if my_libs == 1:
                    s -= 12  # 단수로 들어가는 수
                for q in self._nb(r, c):
                    if self.g[q[0]][q[1]] == 2 and len(self._group(self.g, *q)[1]) == 1 and my_libs > 1:
                        s += 8  # 단수 당한 내 돌 살리기
                    if g[q[0]][q[1]] == 1 and len(self._group(g, *q)[1]) == 1:
                        s += 4  # 상대를 단수로
                s += 2 - (abs(r - 4) + abs(c - 4)) * 0.25  # 초반엔 가운데 쪽
                scored.append((s, self._name(r, c)))
        scored.sort(reverse=True)
        out = [m for s, m in scored[:6] if s > -5]
        if self.passes == 1 and (not out or scored[0][0] < 3):
            return ["패스"] + out  # 상대가 패스했고 둘 곳이 마땅치 않으면 끝내자
        return out or ["패스"]

    def ai_move(self, move: str) -> None:
        if move == "패스":
            self._pass()
        else:
            self._play(*self._pos(move), 2)

    def winner(self) -> str | None:
        if not self.final:
            return None
        b, w = self.final[1], self.final[2]
        self.how = f"계가: 도전자(흑) {b}  ·  하루(백, 덤 {self.KOMI}) {w}  (죽은 돌 판정은 하지 않아요)"
        return "human" if b > w else "haru"


# ================================================================== 장기
class Janggi(BoardGame):
    name = "장기"
    how = "!수 b9c7 (출발칸+도착칸, 가로 a~i / 세로 0~9)  ·  !기권  ·  !보드  (도전자: 초, 아래쪽 / 하루: 한, 위쪽)"
    VAL = {"K": 1000, "R": 13, "C": 7, "H": 5, "E": 3, "A": 3, "P": 2}
    CHO_NAMES = {"K": "초", "R": "차", "C": "포", "H": "마", "E": "상", "A": "사", "P": "졸"}
    HAN_NAMES = {"K": "漢", "R": "車", "C": "包", "H": "馬", "E": "象", "A": "士", "P": "兵"}
    PALACE = {"H": {(r, c) for r in range(0, 3) for c in range(3, 6)},
              "C": {(r, c) for r in range(7, 10) for c in range(3, 6)}}
    CENTERS = {(1, 4), (8, 4)}
    DIAG_LINES = [[(0, 3), (1, 4), (2, 5)], [(0, 5), (1, 4), (2, 3)], [(7, 3), (8, 4), (9, 5)], [(7, 5), (8, 4), (9, 3)]]

    def __init__(self, llm, persona_line):
        super().__init__(llm, persona_line)
        self.b: dict[tuple[int, int], tuple[str, str]] = {}
        back = ["R", "H", "E", "A", None, "A", "E", "H", "R"]
        for c, t in enumerate(back):
            if t:
                self.b[(0, c)] = ("H", t)
                self.b[(9, c)] = ("C", t)
        self.b[(1, 4)], self.b[(8, 4)] = ("H", "K"), ("C", "K")
        for c in (1, 7):
            self.b[(2, c)], self.b[(7, c)] = ("H", "C"), ("C", "C")
        for c in (0, 2, 4, 6, 8):
            self.b[(3, c)], self.b[(6, c)] = ("H", "P"), ("C", "P")
        self.turn = "C"

    def render(self) -> str:
        rows = ["　ａｂｃｄｅｆｇｈｉ"]
        for r in range(10):
            cells = []
            for c in range(9):
                p = self.b.get((r, c))
                cells.append((self.CHO_NAMES if p[0] == "C" else self.HAN_NAMES)[p[1]] if p else "・")
            rows.append(f"{'０１２３４５６７８９'[r]}" + "".join(cells))
        rows.append("한글: 도전자(초) / 한자: 하루(한)")
        return "\n".join(rows)

    @staticmethod
    def _on(r, c) -> bool:
        return 0 <= r < 10 and 0 <= c < 9

    def _diag_nb(self, p):
        if p in self.CENTERS:
            r, c = p
            return [(r + dr, c + dc) for dr in (-1, 1) for dc in (-1, 1)]
        for line in self.DIAG_LINES:
            if p in (line[0], line[2]):
                return [line[1]]
        return []

    def _pseudo(self, side: str, b=None):
        b = self.b if b is None else b
        out = []
        for (r, c), (s, t) in list(b.items()):
            if s != side:
                continue
            p = (r, c)

            def add(q):
                if self._on(*q) and (q not in b or b[q][0] != side):
                    out.append((p, q))

            if t in ("K", "A"):
                for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    q = (r + dr, c + dc)
                    if q in self.PALACE[side]:
                        add(q)
                for q in self._diag_nb(p):
                    if q in self.PALACE[side]:
                        add(q)
            elif t == "R":
                for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    rr, cc = r + dr, c + dc
                    while self._on(rr, cc):
                        add((rr, cc))
                        if (rr, cc) in b:
                            break
                        rr, cc = rr + dr, cc + dc
                for line in self.DIAG_LINES:
                    if p in line:
                        i = line.index(p)
                        for step in (1, -1):
                            j = i + step
                            while 0 <= j < 3:
                                add(line[j])
                                if line[j] in b:
                                    break
                                j += step
            elif t == "C":
                for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    rr, cc = r + dr, c + dc
                    while self._on(rr, cc) and (rr, cc) not in b:
                        rr, cc = rr + dr, cc + dc
                    if not self._on(rr, cc) or b[(rr, cc)][1] == "C":
                        continue  # 넘을 말이 없거나 포는 포를 넘지 못한다
                    rr, cc = rr + dr, cc + dc
                    while self._on(rr, cc):
                        if (rr, cc) in b:
                            if b[(rr, cc)][0] != side and b[(rr, cc)][1] != "C":
                                out.append((p, (rr, cc)))
                            break
                        out.append((p, (rr, cc)))
                        rr, cc = rr + dr, cc + dc
                for line in self.DIAG_LINES:
                    if p in (line[0], line[2]) and line[1] in b and b[line[1]][1] != "C":
                        q = line[2] if p == line[0] else line[0]
                        if q not in b or (b[q][0] != side and b[q][1] != "C"):
                            out.append((p, q))
            elif t in ("H", "E"):
                for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    s1 = (r + dr, c + dc)
                    if not self._on(*s1) or s1 in b:
                        continue
                    perps = ((dc, dr), (-dc, -dr))
                    for pr, pc in perps:
                        s2 = (s1[0] + dr + pr, s1[1] + dc + pc)
                        if t == "H":
                            add(s2)
                        elif self._on(*s2) and s2 not in b:
                            add((s2[0] + dr + pr, s2[1] + dc + pc))
            elif t == "P":
                f = -1 if side == "C" else 1
                for q in ((r + f, c), (r, c - 1), (r, c + 1)):
                    add(q)
                enemy = "H" if side == "C" else "C"
                if p in self.PALACE[enemy]:
                    for q in self._diag_nb(p):
                        if q[0] == r + f:
                            add(q)
        return out

    def _apply(self, b, mv):
        nb = dict(b)
        nb[mv[1]] = nb.pop(mv[0])
        return nb

    def _in_check(self, side: str, b) -> bool:
        king = next((p for p, v in b.items() if v == (side, "K")), None)
        enemy = "H" if side == "C" else "C"
        return king is None or any(q == king for _p, q in self._pseudo(enemy, b))

    def _legal(self, side: str):
        return [mv for mv in self._pseudo(side) if not self._in_check(side, self._apply(self.b, mv))]

    @staticmethod
    def _sq(p) -> str:
        return f"{'abcdefghi'[p[1]]}{p[0]}"

    def _parse(self, text: str):
        m = re.match(r"^([a-iA-I])\s*(\d)\s*[-~ ]?\s*([a-iA-I])\s*(\d)$", text.strip())
        if not m:
            return None
        col = lambda ch: "abcdefghi".index(ch.lower())
        return (int(m.group(2)), col(m.group(1))), (int(m.group(4)), col(m.group(3)))

    def human_move(self, text: str) -> str | None:
        mv = self._parse(text)
        if not mv:
            return "표기가 틀렸어요 (예: b9c7 — 출발칸 b9, 도착칸 c7)"
        if mv not in self._legal("C"):
            return "규칙상 둘 수 없는 수예요 (장군을 피해야 하는지도 확인!)"
        self.b = self._apply(self.b, mv)
        self.last = self._sq(mv[0]) + self._sq(mv[1])
        self.turn = "H"
        return None

    def candidates(self) -> list[str]:
        scored = []
        for mv in self._legal("H"):
            s = random.random() * 0.3
            cap = self.b.get(mv[1])
            mover = self.b[mv[0]][1]
            if cap:
                s += self.VAL[cap[1]] * 10
            nb = self._apply(self.b, mv)
            if self._in_check("C", nb):
                s += 3
            if any(q == mv[1] for _p, q in self._pseudo("C", nb)):
                s -= self.VAL[mover] * 8
            scored.append((s, self._sq(mv[0]) + self._sq(mv[1])))
        scored.sort(reverse=True)
        return [m for _s, m in scored[:8]]

    def ai_move(self, move: str) -> None:
        self.b = self._apply(self.b, self._parse(move))
        self.turn = "C"

    def winner(self) -> str | None:
        if not self._legal(self.turn):
            return "haru" if self.turn == "C" else "human"
        return None


BOARD_GAMES = {"체스": Chess, "오목": Omok, "바둑": Baduk, "장기": Janggi}
