"""하루가 스스로 웹 검색하기 테스트 (가짜 Claude 서버). python -I -X utf8 test_search.py <복사본>"""
import os
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
os.environ["FAKE_KEY"] = "x"
import yaml  # noqa: E402

cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
cfg["llm"].update({"provider": "anthropic", "api_key_env": "FAKE_KEY"})
(root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")

import engine.llm as L  # noqa: E402

sent = []
MODE = {"search": True, "pause": False}


def fake_post(url, headers, body, timeout=60):
    sent.append(body)
    if not body.get("tools") or not MODE["search"]:
        return {"content": [{"type": "text", "text": "하하이~ 반가워요!"}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 100, "output_tokens": 20}}
    if MODE["pause"]:  # 첫 응답은 검색 도중 멈춤
        MODE["pause"] = False
        return {"content": [{"type": "text", "text": "잠깐 찾아볼게"},
                            {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "김치찌개 레시피"}}],
                "stop_reason": "pause_turn",
                "usage": {"input_tokens": 500, "output_tokens": 30, "server_tool_use": {"web_search_requests": 1}}}
    return {"content": [{"type": "text", "text": "찾아볼게요~"},
                        {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "김치찌개 레시피"}},
                        {"type": "web_search_tool_result", "tool_use_id": "s1", "content": [{"type": "web_search_result", "url": "https://recipe.example/1", "title": "김치찌개"}]},
                        {"type": "text", "text": "찾아보니 신김치랑 돼지고기를 볶다가 물 붓고 끓이면 된대요!"},
                        {"type": "text", "text": " 두부랑 파는 마지막에 넣어요."}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 4000, "output_tokens": 60, "server_tool_use": {"web_search_requests": 1}}}


L._post = fake_post
from engine.brain import Brain  # noqa: E402

ok = fail = 0


def check(name, cond, info=""):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(f"  {'✓' if cond else '✗'} {name}" + ("" if cond else f"  {info}"))


b = Brain(root, test=True)
n = len(sent)
r = b.respond("민트", "김치찌개 레시피 알려줘")
body = sent[n]
tool = (body.get("tools") or [{}])[0]
check("검색 도구를 줌", tool.get("type") == "web_search_20260209" and tool.get("max_uses") == 1, body.get("tools"))
check("검색 안내가 하루에게", "[검색]" in body["messages"][0]["content"])
check("검색 뒤 대답만 사용 (혼잣말 빠짐)", r.text.startswith("찾아보니 신김치") and "찾아볼게요" not in r.text, r.text)
check("여러 조각 이어붙임", "두부랑 파" in r.text, r.text)
check("플래그", "웹 검색:1번" in r.flags, r.flags)
u = b.db.usage_summary()
check("검색 비용 기록", sum(p.get("searches", 0) for p in u["by_purpose"]) >= 1 or u.get("searches", 0) >= 1, u)

MODE["pause"] = True
n = len(sent)
r = b.respond("콩", "된장찌개 끓이는 법 알려줘")
check("검색이 멈추면 이어서 요청", len(sent) - n == 2 and sent[-1]["messages"][-1]["role"] == "assistant", len(sent) - n)
check("이어서 받은 대답", r.text.startswith("찾아보니"), r.text)

n = len(sent)
b.respond("별", "대통령 누구 뽑았어?")
check("금지 주제는 검색 도구 없음", all(not x.get("tools") for x in sent[n:]), [bool(x.get("tools")) for x in sent[n:]])
n = len(sent)
b.respond("별", "코인 뭐 사야 돼?")
check("조심 주제(투자)도 검색 도구 없음", all(not x.get("tools") for x in sent[n:]))
n = len(sent)
b.respond("별", "!하루야노래해 테스트래퍼 - 별빛 산책")
check("노래 신청엔 검색 도구 없음", all(not x.get("tools") for x in sent[n:]))

MODE["search"] = False
r = b.respond("민트", "하루야 안녕")
check("검색 안 하면 그냥 대답", r.text == "하하이~ 반가워요!" and not any(f.startswith("웹 검색") for f in r.flags), (r.text, r.flags))

cfg["live_search"]["general"] = False
(root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
b2 = Brain(root, test=True)
n = len(sent)
b2.respond("민트", "김치찌개 레시피 알려줘")
check("설정으로 끄면 검색 도구 없음", all(not x.get("tools") for x in sent[n:]))
print(f"\n결과: {ok} 통과 / {fail} 실패")
sys.exit(1 if fail else 0)
