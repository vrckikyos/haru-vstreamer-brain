"""구독·후원·랩 비교 검색 테스트 (가짜 Claude 서버). python -I -X utf8 test_events.py <복사본>"""
import os
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
os.environ["FAKE_KEY"] = "x"
import yaml  # noqa: E402

cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
cfg["llm"].update({"provider": "anthropic", "model": "claude-sonnet-5-5", "api_key_env": "FAKE_KEY"})
(root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")

import engine.llm as L  # noqa: E402

sent = []


def fake_post(url, headers, body, timeout=60):
    sent.append(body)
    if (body.get("tools") and isinstance(body.get("system"), str)):  # 웹 검색 요청
        return {"content": [{"type": "text", "text": "결과: 있음\n설명: 정규 앨범을 낸 래퍼다"}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 3000, "output_tokens": 50, "server_tool_use": {"web_search_requests": 1}}}
    return {"content": [{"type": "text", "text": "와 대단해요!"}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 20}}


L._post = fake_post
from engine.brain import Brain  # noqa: E402

ok = fail = 0


def check(name, cond, info=""):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(f"  {'✓' if cond else '✗'} {name}" + ("" if cond else f"  {info}"))


b = Brain(root, test=True)
n = len(sent)
r = b.on_subscribe("민트")
check("구독 인사", r.text.startswith("하하이~ 민트님!") and "새로운 별" in r.text, r.text)
check("구독은 AI 안 부름", len(sent) == n)

r = b.on_donation("콩", 1000)
check("메시지 없는 후원", r.text == "콩님 1,000치즈 감사합니다!", r.text)
r = b.on_donation("콩", 5000, "하루 오늘도 화이팅")
check("후원 + 메시지 답", r.text.startswith("콩님 5,000치즈 감사합니다! 와 대단해요!"), r.text)
check("후원 메모가 AI에게 전달", "[후원]" in sent[-1]["messages"][0]["content"])
r = b.on_donation("콩", 1000, "시발 노잼")
check("욕설 후원 메시지는 감사 인사만", r.text == "콩님 1,000치즈 감사합니다!", r.text)

n = len(sent)
r = b.respond("민트", "빈지노가 하루보다 랩 더 잘하는데")
check("랩 비교 → 검색", any(x.get("tools") and isinstance(x.get("system"), str) for x in sent[n:]), [bool(x.get("tools")) for x in sent[n:]])
check("검색 결과가 하루에게 전달", "실제로 랩을 한다" in sent[-1]["messages"][0]["content"])
check("플래그", "랩 비교 검색:빈지노=있음" in r.flags, r.flags)
n = len(sent)
b.respond("콩", "빈지노가 하루보다 랩 잘해")
check("같은 이름은 다시 검색 안 함", not any(x.get("tools") and isinstance(x.get("system"), str) for x in sent[n:]))
u = b.db.usage_summary()
check("랩 검색 비용 따로 기록", any(p["purpose"] == "랩 검색" for p in u["by_purpose"]), u["by_purpose"])
print(f"\n결과: {ok} 통과 / {fail} 실패")
sys.exit(1 if fail else 0)
