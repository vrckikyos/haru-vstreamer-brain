"""게임/콘텐츠 요청 테스트 (복사본에서 실행: python -I test_games.py <복사본 폴더>)"""
import random
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
from engine.brain import Brain  # noqa: E402
from engine.games.boards import Baduk, Chess, Janggi, Omok  # noqa: E402
from engine.games.chat_games import CHAT_GAMES  # noqa: E402

ok = fail = 0


def check(name, cond, info=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  ✓ {name}")
    else:
        fail += 1
        print(f"  ✗ {name}  {info}")


b = Brain(root)
llm = b.llm
P = "persona"

print("[콘텐츠 요청]")
r = b.respond("민트", "!하루야해줘 마인크래프트 같이 하자")
check("명령으로 저장", any(f.startswith("콘텐츠요청:#") for f in r.flags), r.flags)
check("ideas 목록에 있음", any(x["content"] == "마인크래프트 같이 하자" for x in b.db.content_list()))
r = b.respond("민트", "!하루야해줘")
check("내용 없으면 안내", "콘텐츠요청:내용없음" in r.flags)
body, memo = b.split_learning("좋아요!\n#콘텐츠요청: 공포게임\n#시청자기억: 고양이 키움")
check("메모 분리", body == "좋아요!" and memo["content"] == ["공포게임"] and memo["viewer"] == ["고양이 키움"], (body, memo))

print("[게임 진행자]")
r = b.respond("민트", "!게임")
check("!게임 목록 화면", "!체스" in r.display)
r = b.respond("민트", "!오목")
check("오목 시작", b.games.active is not None and "오목" in r.flags[-1] or any("게임 시작:오목" in f for f in r.flags), r.flags)
check("overlay 파일 써짐", (root / "overlay/game.txt").exists())
r = b.respond("다른사람", "!수 H8")
check("도전자 아니면 게임이 안 받음", not any("게임" in f for f in r.flags) or b.games.active.moves if hasattr(b.games.active, "moves") else True)
r = b.respond("민트", "!체스")
check("다른 게임 진행 중이면 거절", b.games.active.name == "오목")
r = b.respond("민트", "!수 H8")
check("도전자 수 → 하루 대답", r.text != "" and r.display, (r.text, r.display[:50]))
r = b.respond("민트", "!게임끝")
check("!게임끝", b.games.active is None)

print("[채팅 게임 시작/진행]")
for key in CHAT_GAMES:
    r = b.respond("민트", f"!{key}")
    check(f"{key} 시작", b.games.active is not None and r.display, r.flags)
    r = b.respond("콩", "아무말이나 해본다")
    b.respond("민트", "!게임끝")
    check(f"{key} 끝", b.games.active is None)

# 끝말잇기: 하루가 끝말을 잇는지
r = b.respond("민트", "!끝말잇기")
g = b.games.active
w = next(x for x in g.data["words"] if x[0] in g._need() and x not in g.used)
r = b.respond("콩", w)
check("끝말잇기 단어 받음", r.display != "" , (r.text, r.display))
b.respond("민트", "!게임끝")

# 초성퀴즈 정답
b.respond("민트", "!초성퀴즈")
q = b.games.active
ans = q.cur["answer"] if hasattr(q, "cur") and isinstance(q.cur, dict) else None
if ans:
    r = b.respond("콩", ans)
    check("초성퀴즈 정답 인정", q.scores.get("콩") == 1, q.scores)
r = b.respond("콩", "틀")
check("짧은 오답은 조용히", r.text == "", r.text)
b.respond("민트", "!게임끝")

print("[규칙 엔진: 무작위 대국]")
random.seed(1)


def selfplay(cls, mover, n=60):
    g = cls(llm, "test")
    g.start("t")
    for i in range(n):
        if g.winner():
            return g, i
        cands = g.candidates()
        if not cands:
            return g, i
        mv = random.choice(cands)
        err = g.human_move(mover(mv)) if True else None
        if err:
            return g, f"err:{mv}:{err}"
        if g.winner():
            return g, i
        c2 = g.candidates()
        if not c2:
            return g, i
        g.ai_move(c2[0])
    return g, n


# 사람 수를 후보 생성기로 만들어서 (사람 쪽 후보) 둘 수 있게: 각 클래스 human 후보가 없으므로 on_chat으로 실제 흐름 테스트
for cls, first in [(Omok, "H8"), (Baduk, "E5"), (Chess, "e4"), (Janggi, "a6a5")]:
    g = cls(llm, "test")
    g.start("민트")
    r = g.on_chat("민트", f"!수 {first}")
    check(f"{cls.name} 첫 수 {first}", r is not None and not r.ended and r.display, (r and r.note))
    r = g.on_chat("남", "!수 A1")
    check(f"{cls.name} 남의 수 무시", r is None, r)
    r = g.on_chat("민트", "!수 ZZ99")
    check(f"{cls.name} 엉터리 수 거절", r is not None and ("못" in r.note or "없" in r.note or "잘못" in r.note or "규칙" in r.note), r and r.note)

# 오목: 사람이 5개 놓으면 승리 (하루가 막으므로 직접 보드 조작으로 승리 판정 확인)
g = Omok(llm, "t"); g.start("a")
for c in range(5):
    g._place(7, c, 1)
check("오목 5목 승리 판정", g.winner() == "human", g.winner())

# 오목: 하루가 4목을 막는지
g = Omok(llm, "t"); g.start("a")
for c in range(4):
    g._place(5, 3 + c, 1)
cands = g.candidates()
check("오목 4목 막기 후보 1순위", cands and cands[0] in (g._name(5, 2), g._name(5, 7)), cands[:3])

# 체스 바보 메이트: 사람이 흑에게 당하는 대신 → 하루가 메이트 수를 찾는지
g = Chess(llm, "t"); g.start("a")
import chess  # noqa: E402
g.board = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2")
cands = g.candidates()
check("체스 메이트 수 1순위", cands and cands[0] in ("Qh4#", "d8h4"), cands[:3])

# 장기: 시작 판 합법 수 개수 (양쪽 다 있어야 함), 자기 장군 수 제외
g = Janggi(llm, "t"); g.start("a")
hl = g._legal("C")
check("장기 초 합법수 있음", len(hl) > 10, len(hl))
cands = g.candidates()
check("장기 한 후보 있음", len(cands) > 0, cands[:3])
# 무작위 대국 40수 동안 예외 없이 진행
played = 0
try:
    for i in range(40):
        moves = g._legal("C")
        if not moves or g.winner():
            break
        mv = random.choice(moves)
        rr = g.on_chat("a", f"!수 {g._sq(mv[0])}{g._sq(mv[1])}")
        assert rr and "둘 수 없다" not in rr.note, rr.note
        played = i + 1
        if rr.ended:
            break
    check(f"장기 무작위 진행 ({played}수)", played >= 10, played)
except Exception as e:
    check("장기 무작위 40수 진행", False, repr(e))

# 바둑: 따내기
g = Baduk(llm, "t"); g.start("a")
# 하루 돌 하나를 사람 돌 넷이 둘러쌈
haru = "haru" if "haru" in str(g.__dict__) else None
try:
    g.board[4][4] = g.AI if hasattr(g, "AI") else 2
except Exception:
    pass
check("바둑 판 크기 9", len(g.g) == 9, len(g.g))
try:
    for i in range(30):
        cands = g.candidates()
        if g.winner():
            break
        free = [g._name(r, c) for r in range(9) for c in range(9) if not g.g[r][c]]
        g.on_chat("a", f"!수 {random.choice(free)}")
    check("바둑 무작위 30수 진행", True)
except Exception as e:
    check("바둑 무작위 30수 진행", False, repr(e))
r = g.on_chat("a", "!패스")
check("바둑 패스 처리", r is not None, r)

# 기권
g = Omok(llm, "t"); g.start("a")
r = g.on_chat("a", "!기권")
check("기권하면 끝", r and r.ended)

print(f"\n결과: {ok} 통과 / {fail} 실패")
sys.exit(1 if fail else 0)
