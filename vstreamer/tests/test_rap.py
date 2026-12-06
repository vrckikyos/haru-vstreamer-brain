"""하루의 작사 테스트 (가짜 Claude 서버, 가사는 테스트용으로 지어낸 것). python -I -X utf8 test_rap.py <복사본>"""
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
from engine.rapwriter import parse_rap_request  # noqa: E402

sent = []
LYRIC = [f"테스트 {i}번째 줄 라임은 맞췄지" for i in range(1, 17)]
NEXT = {"bad": 0}


def fake_post(url, headers, body, timeout=60):
    sent.append(body)
    sysmsg = body.get("system")
    if isinstance(sysmsg, str) and "작사 원칙" in sysmsg:
        n = int(sysmsg.split("정확히 ")[1].split("마디")[0])
        lines = LYRIC[:n]
        if NEXT["bad"]:
            NEXT["bad"] -= 1
            lines = ["시발 이건 안 돼"] + lines[1:]
        text = "소개: 민트님을 위해 하루가 써봤어! 가사 맘에 들어?\n가사:\n" + "\n".join(f"{i+1}. {l}" for i, l in enumerate(lines))
        return {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 3000, "output_tokens": 400}}
    return {"content": [{"type": "text", "text": "그건 하루가 말하기 어려워~"}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 20}}


L._post = fake_post
from engine.brain import Brain  # noqa: E402

ok = fail = 0


def check(name, cond, info=""):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(f"  {'✓' if cond else '✗'} {name}" + ("" if cond else f"  {info}"))


cases = {"16마디 써봐": ("가사", 16), "하루야 8마디 가사 써줘": ("가사", 8), "훅 써줘": ("훅", 8),
         "4마디 훅 하나 만들어줘": ("훅", 4), "곱창 주제로 벌스 써봐": ("벌스", 16), "열여섯 마디 뱉어봐": ("가사", 16),
         "랩 가사 하나 지어줘": ("가사", 8), "100마디 써줘": ("가사", 32), "프리스타일 한번 해봐": ("가사", 8)}
for c, (kind, bars) in cases.items():
    r = parse_rap_request(c)
    check(f"감지: {c} → {kind} {bars}마디", r == {"kind": kind, "bars": bars}, r)
for c in ["가사 좋다", "이 노래 가사 어디가 와닿아?", "하루 나랑 디스전 하자 16마디 써", "!하루야노래해 a - b", "랩 잘한다"]:
    check(f"감지 안 함: {c}", parse_rap_request(c) is None, parse_rap_request(c))

b = Brain(root, test=True)
n = len(sent)
r = b.respond("민트", "명왕성 주제로 16마디 써봐")
body = sent[n]
check("작사는 따로 부름 (작사 원칙 + 16마디)", isinstance(body["system"], str) and "정확히 16마디" in body["system"])
check("하루의 지식·기억이 재료로", "명왕성" in body["system"] and "곱창" in body["system"] and "기억 ·" in body["system"])
check("작사는 생각을 더 깊게", body.get("output_config", {}).get("effort") == "medium" and body["max_tokens"] >= 3000, body.get("output_config"))
check("시청자 부탁 전달", "명왕성 주제로 16마디" in body["messages"][0]["content"])
lines = r.text.splitlines()
check("소개 + 16줄", lines[0].startswith("민트님을 위해") and len(lines) == 17, len(lines))
check("줄 번호 지움", lines[1] == "테스트 1번째 줄 라임은 맞췄지", lines[1])
check("방송 화면에 가사", r.display.startswith("🎤 하루의 가사 (16마디)") and "테스트 16번째" in r.display, r.display[:40])
check("플래그", "작사:가사 16/16마디" in r.flags and any(f.startswith("가사 저장:#") for f in r.flags), r.flags)
rows = b.db.raps()
check("가사 저장", len(rows) == 1 and rows[0]["bars"] == 16 and rows[0]["lyrics"].count("\n") == 15)
check("보관 표시", b.db.keep_rap(rows[0]["id"]) and len(b.db.raps(keep_only=True)) == 1)

NEXT["bad"] = 1
r = b.respond("콩", "훅 써줘")
check("금지어 섞이면 다시 씀", any(f.startswith("작사 다시:금지어") for f in r.flags) and "시발" not in r.text, r.flags)
check("훅 8마디", "작사:훅 8/8마디" in r.flags, r.flags)

n = len(sent)
r = b.respond("별", "정치 얘기로 16마디 써봐 대통령 뽑았어?")
check("금지 주제면 작사 안 함", not any(isinstance(x.get("system"), str) and "작사 원칙" in x["system"] for x in sent[n:]), r.flags)

cfg["rap_writing"] = False
(root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
b2 = Brain(root, test=True)
n = len(sent)
b2.respond("민트", "16마디 써봐")
check("설정으로 끄면 작사 안 함", not any(isinstance(x.get("system"), str) and "작사 원칙" in x["system"] for x in sent[n:]))
print(f"\n결과: {ok} 통과 / {fail} 실패")
sys.exit(1 if fail else 0)
