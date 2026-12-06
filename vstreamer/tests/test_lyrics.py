"""가사 구절 고르기 테스트 (가짜 Claude 서버, 가사는 지어낸 문장). python -I -X utf8 test_lyrics.py <복사본>"""
import os, sys
from pathlib import Path
root = Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root))
os.environ["FAKE_KEY"] = "x"
import yaml
cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
cfg["llm"].update({"provider": "anthropic", "api_key_env": "FAKE_KEY"})
(root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
import engine.llm as L
sent = []
SEARCH_REPLY = {"v": "결과: 찾음\n노래: 테스트래퍼 - 별빛 산책\n부분: 2절 끝에서 혼자 걷는 밤을 이야기하는 부분\n인용: 별빛을 따라 걷는다\n이유: 외로워도 묵묵히 걷는 모습이\n명왕성 같아서 마음이 간다."}
def fake_post(url, headers, body, timeout=60):
    sent.append(body)
    if (body.get("tools") and isinstance(body.get("system"), str)):
        return {"content": [{"type": "text", "text": SEARCH_REPLY["v"]},
                            {"type": "web_search_tool_result", "content": [{"type": "web_search_result", "url": "https://lyrics.example/1"}]}],
                "stop_reason": "end_turn", "usage": {"input_tokens": 3000, "output_tokens": 80, "server_tool_use": {"web_search_requests": 2}}}
    return {"content": [{"type": "text", "text": "그 부분 진짜 좋아!"}], "stop_reason": "end_turn", "usage": {"input_tokens": 100, "output_tokens": 20}}
L._post = fake_post
from engine.brain import Brain
from engine.factcheck import is_lyric_ask
ok = fail = 0
def check(name, cond, info=""):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(f"  {'✓' if cond else '✗'} {name}" + ("" if cond else f"  {info}"))

for s in ["테스트래퍼 별빛 산책 가사 중에 어디가 와닿아?", "이 노래 가사에서 제일 좋아하는 구절 뭐야", "펀치라인 중에 최애 골라줘", "가사 중 인상깊은 부분 있어?"]:
    check(f"감지: {s}", is_lyric_ask(s))
for s in ["가사 어디서 봐?", "하루야 안녕", "!하루야노래해 테스트래퍼 - 별빛 산책", "노래 좋아해?"]:
    check(f"감지 안 함: {s}", not is_lyric_ask(s))

b = Brain(root, test=True)
n = len(sent)
r = b.respond("민트", "테스트래퍼 별빛 산책 가사 중에 어디가 와닿아?")
check("검색함", any(x.get("tools") and isinstance(x.get("system"), str) for x in sent[n:]))
q = sent[-1]["messages"][0]["content"]
check("고른 부분·인용·이유가 하루에게", "2절 끝" in q and "별빛을 따라 걷는다" in q and "명왕성 같아서" in q, q)
check("플래그", "가사 구절:테스트래퍼 - 별빛 산책=찾음" in r.flags, r.flags)
rows = b.db.conn.execute("SELECT * FROM impressions").fetchall()
check("해석은 기억에 저장", len(rows) == 1 and rows[0]["lyrics_note"].startswith("[와닿은 구절]") and "명왕성" in rows[0]["lyrics_note"], [dict(x) for x in rows])
check("가사 원문(인용)은 저장 안 함", all("별빛을 따라" not in (x["lyrics_note"] + x["impression"]) for x in rows))
n = len(sent)
r = b.respond("콩", "별빛 산책 가사 중에 제일 좋아하는 구절 뭐야?")
check("두 번째는 검색 안 하고 기억 사용", not any(x.get("tools") and isinstance(x.get("system"), str) for x in sent[n:]), r.flags)
check("기억 내용 전달", "전에 직접 골라둔" in sent[-1]["messages"][0]["content"])
SEARCH_REPLY["v"] = "결과: 노래모름\n노래: \n부분: \n인용: \n이유: "
r = b.respond("별", "이 노래 가사 어디가 와닿아?")
check("노래 모르면 다시 물어봄", "다시 물어본다" in sent[-1]["messages"][0]["content"], r.flags)
u = b.db.usage_summary()
check("가사 검색 비용 따로", any(p["purpose"] == "가사 검색" for p in u["by_purpose"]), u["by_purpose"])
# 무료 연결: 검색 못 함 → 확인 못 했다고
os.environ["GEMINI_API_KEY"] = "k"
L._post = lambda url, h, body, timeout=60: (sent.append(body), {"choices": [{"message": {"content": "다시 보고 올게!"}}], "usage": {}})[1]
bf = Brain(root, test=True, free=True)
r = bf.respond("민트", "다른가수 새벽 가사 중에 어디가 와닿아?")
check("무료 연결은 확인 못 함 안내", "확인하지 못했다" in sent[-1]["messages"][-1]["content"] and "가사 구절:?=모름" in r.flags, r.flags)
print(f"\n결과: {ok} 통과 / {fail} 실패"); sys.exit(1 if fail else 0)
