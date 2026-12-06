"""--free (Gemini 무료 연결) 테스트. python -I -X utf8 test_free.py <복사본>"""
import os, sys
from pathlib import Path
root = Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root))
os.environ.pop("GEMINI_API_KEY", None)
import engine.llm as L
from engine.llm import LLMError
sent = []
def fake_post(url, headers, body, timeout=60):
    sent.append((url, headers, body))
    return {"choices": [{"message": {"content": "하하이~ 반가워요!"}}], "usage": {"prompt_tokens": 900, "completion_tokens": 30}}
L._post = fake_post
from engine.brain import Brain
ok = fail = 0
def check(name, cond, info=""):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(f"  {'✓' if cond else '✗'} {name}" + ("" if cond else f"  {info}"))

b = Brain(root, test=True, free=True)
check("키 없으면 안내", "GEMINI_API_KEY" in b.llm.missing_key, b.llm.missing_key)
try:
    b.llm.generate("x", [{"role": "user", "content": "hi"}]); check("키 없으면 부르지 않음", False)
except LLMError:
    check("키 없으면 부르지 않음", not sent)
os.environ["GEMINI_API_KEY"] = "k"
b = Brain(root, test=True, free=True)
check("free 표시", b.free and b.llm.provider == "openai_compatible")
r = b.respond("민트", "하하이~ 처음 왔어요")
url, h, body = sent[-1]
check("Gemini 주소", url == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", url)
check("키는 헤더로", h.get("authorization") == "Bearer k")
check("모델", body["model"] == "gemini-3.5-flash-lite", body["model"])
check("reasoning_effort", body.get("reasoning_effort") == "low", body)
check("system에 성격 포함", body["messages"][0]["role"] == "system" and "아델리아" in body["messages"][0]["content"])
check("답 나옴", "반가워요" in r.text, r.text)
n = len(sent)
r = b.respond("민트", "빈지노가 하루보다 랩 더 잘하는데")
check("랩 비교는 검색 없이 진행", len(sent) == n + 1 and all("anthropic" not in u for u, _, _ in sent), [u for u, _, _ in sent[n:]])
check("랩 비교 '모름' 처리", any("모름" in f for f in r.flags), r.flags)
u = b.db.usage_summary()
check("비용 0원 기록", u and sum(p["cost"] for p in u["by_purpose"]) == 0, u)
b2 = Brain(root, test=True)
check("--free 없으면 Claude 그대로", b2.llm.provider == "anthropic" and not b2.free)
print(f"\n결과: {ok} 통과 / {fail} 실패"); sys.exit(1 if fail else 0)
