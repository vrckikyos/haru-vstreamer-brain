"""캐싱·비용 기록 테스트 (가짜 Claude 서버). python -I -X utf8 test_cost.py <복사본>"""
import os
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
os.environ["FAKE_KEY"] = "test-not-a-real-key"

import yaml  # noqa: E402

cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
cfg["llm"].update({"provider": "anthropic", "model": "claude-sonnet-5-5", "api_key_env": "FAKE_KEY"})
(root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")

import engine.llm as L  # noqa: E402

sent = []


def fake_post(url, headers, body, timeout=60):
    sent.append(body)
    first = len(sent) == 1
    return {"content": [{"type": "text", "text": "하하이~ 안녕하세요 하루에요!"}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 300, "output_tokens": 150,
                      "cache_read_input_tokens": 0 if first else 2000,
                      "cache_creation_input_tokens": 2000 if first else 0}}


L._post = fake_post
from engine.brain import Brain  # noqa: E402
from engine.report import make_report, usage_lines  # noqa: E402

ok = fail = 0


def check(name, cond, info=""):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(f"  {'✓' if cond else '✗'} {name}" + ("" if cond else f"  {info}"))


b = Brain(root)
b.respond("민트", "하하이~")
b.respond("콩", "너 AI지?")
s1, s2 = sent[0]["system"], sent[1]["system"]
check("system이 [고정, 변동] 두 덩어리", isinstance(s1, list) and len(s1) == 2, type(s1))
check("고정부에만 캐시 표시", "cache_control" in s1[0] and "cache_control" not in s1[1])
check("다른 시청자·채팅에도 고정부가 글자까지 똑같음", s1[0]["text"] == s2[0]["text"])
check("변동부는 다름 (시청자 정보)", s1[1]["text"] != s2[1]["text"])
check("고정부에 시청자 닉네임 없음", "민트" not in s1[0]["text"] and "콩" not in s1[0]["text"])
print(f"    (고정부 {len(s1[0]['text'])}자 / 변동부 {len(s1[1]['text'])}자)")

u = b.db.usage_summary()
check("호출 2번 기록", u["calls"] == 2, u)
# 1번: 300*2 + 150*10 + 2000*2.5 = 7100 / 2번: 300*2 + 150*10 + 2000*0.1 = 2300 → 9400 / 1e6
check("비용 계산", abs(u["cost"] - 0.0094) < 1e-9, u["cost"])
check("용도=대화", u["by_purpose"][0]["purpose"] == "대화")
lines = usage_lines(b)
check("요약 줄에 원화", any("원)" in x for x in lines), lines)
print("   " + "\n   ".join(lines))

# 테스트 모드: 비용은 메모리에만
t = Brain(root, test=True)
t.respond("민트", "안녕")
check("테스트 모드도 비용은 셈 (메모리)", t.db.usage_summary()["calls"] >= 1)
check("테스트 모드 기록은 진짜 DB에 안 들어감", Brain(root).db.usage_summary()["calls"] == 2)

path, summ = make_report(b, lambda t: [], root, log=lambda *a: None)
txt = path.read_text(encoding="utf-8")
check("리포트에 비용 섹션", "API 비용" in txt and "$0.009" in txt, txt[-400:])
print(f"\n결과: {ok} 통과 / {fail} 실패")
sys.exit(1 if fail else 0)
