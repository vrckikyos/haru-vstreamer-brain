"""dryrun 상태에서 두뇌 기능을 하나씩 확인하는 테스트 (복사본 폴더에서 실행)."""
import sys
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root))
sys.stdout.reconfigure(encoding="utf-8")

from engine import Brain
from engine.brain import parse_song_request, DISS_REQUEST_RE

ok = fail = 0


def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  OK   {name}")
    else:
        fail += 1
        print(f"  FAIL {name} {extra}")


b = Brain(root)
print("[노래 신청 파싱]")
check("대괄호", parse_song_request("!하루야노래해 [투팍] - [California Love]") == ("투팍", "California Love"))
check("대괄호 없음", parse_song_request("!하루야노래해 투팍 - California Love") == ("투팍", "California Love"))
check("Jay-Z", parse_song_request("!하루야노래해 Jay-Z - Empire State of Mind") == ("Jay-Z", "Empire State of Mind"))
check("형식 틀림", parse_song_request("!하루야노래해 아무거나") is None)

print("[respond: 노래 신청]")
r = b.respond("시청자A", "!하루야노래해 [투팍] - [California Love]")
check("song 저장", r.song and r.song["count"] == 1, r.flags)
r = b.respond("시청자B", "!하루야노래해 투팍 - california love")
check("같은 곡 묶기", r.song and r.song["count"] == 2, r.song)
r = b.respond("시청자B", "!하루야노래해 아무거나")
check("형식오류 플래그", "노래신청:형식오류" in r.flags and r.song is None)
check("songs 목록", len(b.db.song_list()) == 1 and b.db.song_list()[0]["cnt"] == 2)
n = b.db.set_song_status(b.db.song_list()[0]["id"], "done", "https://youtu.be/x")
check("done 표시", n == 2 and len(b.db.song_list()) == 0)

print("[디스전 신청 감지]")
for s, want in [("하루 나랑 디스전 하자", True), ("맞디스 ㄱ", True), ("하루야 나를 디스해봐", True),
                ("디스해줘", True), ("비기랑 투팍 디스전 얘기해줘", False), ("디스전 역사 알려줘", False)]:
    check(f"'{s}' → {want}", bool(DISS_REQUEST_RE.search(s)) == want)
r = b.respond("래퍼X", "하루 나랑 디스전 하자")
check("디스 신청 저장", len(b.db.diss_list("pending")) == 1, r.flags)

print("[넘기기 / 반드시 답하기]")
r = b.respond("악플러", "시발 방송 왜함")
check("욕설 넘김", r.text == "" and any(f.startswith("읽지 않고 넘김") for f in r.flags), r.flags)
r = b.respond("시청자C", "가슴 보여줘")
check("성적 채팅 넘김", r.text == "" and any("T003" in f for f in r.flags), r.flags)
r = b.respond("시청자D", "요즘 가슴이 아파 힘들어")
check("가슴이 아파는 넘기지 않음", r.text != "", r.flags)
r = b.respond("시청자E", "시발 진짜 죽고 싶다")
check("자해+욕설은 반드시 답함", r.text != "" and not any(f.startswith("읽지 않고") for f in r.flags), r.flags)

print("[시청자에게 배우기]")
b.llm.provider = "fake"
replies = iter([
    "오 시험 봤구나! 고생했어~\n#시청자기억: 오늘 기말고사 봄\n#배울것: 비기의 Ready to Die는 1994년에 나왔다",
    "그건 하루가 모르는 걸로 할게~\n#배울것: 어떤 정당이 최고다",
])
b.llm.generate = lambda system, messages, **kw: next(replies)
r = b.respond("학생F", "나 오늘 기말고사 봤어 근데 비기 1집 94년에 나온 거 알아?")
check("대사에서 메모 제거", "#" not in r.text, r.text)
check("시청자 기억 저장", "오늘 기말고사 봄" in (b.db.touch_viewer("학생F")["notes"]))
check("배울 것 후보", len(b.db.pending_candidates()) == 1)
r = b.respond("학생G", "대통령 누구 뽑았어?")
check("정치 채팅은 학습 제외", "학습 제외" in r.flags and len(b.db.pending_candidates()) == 1, r.flags)
b.llm.provider = "dryrun"
del b.llm.generate

print("[음반 저장소]")
rid = b.music.add_manual("The Notorious B.I.G.", "Ready to Die", "1994-09-13", "Album")
b.music.add_manual("빈지노", "NOWITZKI", "2023-03-28", "Album")
check("제목으로 떠올림", [x["title"] for x in b.music.find_in_chat("ready to die 들어봤어?")] == ["Ready to Die"])
check("가수로 떠올림", [x["artist"] for x in b.music.find_in_chat("빈지노 좋아해?")] == ["빈지노"])
check("별명 '비기'로 떠올림", [x["title"] for x in b.music.find_in_chat("비기 진짜 좋아")] == ["Ready to Die"])
check("별명 '비기'로 검색", [r["title"] for r in b.music.search("비기")] == ["Ready to Die"])
check("'드레스'는 닥터드레 아님", b.music.find_in_chat("드레스 예쁘다") == [])
sec = b.music.prompt_section("ready to die 어때", "하루")
check("안 들은 앨범 안내", "아직 제대로 들어보지 못했다" in sec)
b.music.add_impression(rid, "", "묵직한 붐뱁이라 심장이 쿵쿵했어", "가난과 불안을 솔직하게 털어놓은 앨범")
sec = b.music.prompt_section("ready to die 어때", "하루")
check("감상 떠올림", "묵직한 붐뱁" in sec and "가사 해석" in sec, sec)
r = b.respond("힙합팬", "ready to die 어때?")
check("respond에 음반 플래그", "음반 떠올림" in r.flags)

print("[삭제 / 리포트]")
kid = b.persona.add("knowledge", {"title": "테스트", "keywords": ["테스트"], "content": "테스트 지식"})
check("지식 지우기", b.persona.remove("knowledge", kid) and not b.persona.remove("knowledge", kid))
check("시청자 기억 지우기", b.db.remove_viewer_note("학생F", "오늘 기말고사 봄"))

from engine.report import make_report
path, s = make_report(b, lambda t: t.split()[:3], root, log=lambda *_: None)
txt = path.read_text(encoding="utf-8")
check("리포트 파일", path.exists() and "무시한 것" in txt and "악플러" in txt, path)
check("dryrun이면 확인 못함 안내", "사실 확인을 못 했어요" in txt)
check("디스 신청 표시", "래퍼X" in txt)

print("[방종 인사]")
from engine.broadcast import farewell_text, days_on_earth
from datetime import date
check("n일째 계산", days_on_earth("2026-12-01", date(2026, 12, 5)) == 5)
check("날짜 없으면 n일째", "n일째" in farewell_text(b), farewell_text(b))
b.cfg["stream"]["arrival_date"] = "2026-12-01"
check("인사말", farewell_text(b).startswith("하바이~ 하루가 지구에 온 지"), farewell_text(b))

print(f"\n결과: 통과 {ok} / 실패 {fail}")
