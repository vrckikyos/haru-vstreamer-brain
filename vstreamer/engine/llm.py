"""답변을 실제로 '생각해서 만드는' AI 모델 연결부.

config.yaml의 llm.provider 로 고른다.
  - anthropic          : Claude API
  - openai_compatible  : OpenAI, 또는 내 컴퓨터에서 돌리는 Ollama / LM Studio 등
  - dryrun             : AI 없이 테스트 (어떤 재료가 넘어가는지만 확인)
외부 라이브러리 없이 표준 기능(urllib)만 쓴다.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


def _post(url: str, headers: dict, body: dict, timeout: int = 60) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"content-type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        hint = {429: " (요청 한도 초과: 잠시 쉬었다가, 무료 등급이면 하루 한도를 확인하세요)",
                503: " (AI 서버가 붐벼요: 잠시 뒤 다시 하거나 다른 모델로 바꿔보세요)"}.get(e.code, "")
        raise LLMError(f"AI 서버 오류 {e.code}{hint}: {e.read().decode('utf-8', 'ignore')[:300]}") from e
    except urllib.error.URLError as e:
        raise LLMError(f"AI 서버에 연결할 수 없어요: {e.reason}") from e
    except (TimeoutError, OSError) as e:  # 응답이 너무 늦을 때 (서버가 붐빌 때 흔함)
        raise LLMError(f"AI 서버가 {timeout}초 안에 대답하지 않았어요. 서버가 붐비는 것 같아요: {e}") from e


class LLM:
    def __init__(self, cfg: dict):
        self.provider = cfg.get("provider", "dryrun")
        self.model = cfg.get("model", "")
        self.temperature = cfg.get("temperature", 0.9)
        self.max_tokens = cfg.get("max_tokens", 1024)
        self.effort = cfg.get("effort", "")  # Claude 전용: low / medium / high (생각을 얼마나 깊게 할지)
        self.base_url = cfg.get("base_url", "")
        key_env = cfg.get("api_key_env", "")
        self.api_key = os.environ.get(key_env, "") if key_env else ""
        # 키가 없어도 노래 신청 목록 보기 같은 다른 명령은 쓸 수 있게, 오류는 AI를 실제로 부를 때 낸다
        self.missing_key = (f"API 키가 없어요. 환경변수 {key_env} 에 키를 넣고 새 터미널을 여세요."
                            if key_env and not self.api_key and self.provider != "dryrun" else "")
        self.extra = cfg.get("extra") or {}          # OpenAI 방식에서 요청에 더 붙일 값 (예: Gemini reasoning_effort)
        self.cache = cfg.get("cache", True)          # 고정부 캐싱 (Claude 전용)
        self.prices = cfg.get("prices") or {}        # 100만 토큰당 달러
        self.on_usage = None                         # 사용량 기록 함수 (Brain이 연결)
        self.last_searches = 0                       # 마지막 대답에서 하루가 스스로 한 웹 검색 횟수

    def generate(self, system: str | list[str], messages: list[dict], purpose: str = "대화",
                 tools: list[dict] | None = None, effort: str | None = None,
                 max_tokens: int | None = None) -> str:
        """system: 글 하나, 또는 [고정부, 변동부]. 고정부는 Claude가 캐시해서 다음부터 싸게 읽는다.
        tools: Claude 서버 도구(웹 검색 등). 모델이 필요할 때만 스스로 쓴다. 다른 연결에서는 무시된다.
        쓴 검색 횟수는 self.last_searches 에 남는다."""
        self.last_searches = 0
        if self.provider == "dryrun":
            return "(테스트 모드: AI 모델이 연결되면 여기서 하루가 직접 생각한 답변이 나와요)"
        if self.provider == "anthropic":
            if isinstance(system, (list, tuple)):
                blocks = [{"type": "text", "text": t} for t in system if t]
                if self.cache and blocks:
                    blocks[0]["cache_control"] = {"type": "ephemeral"}  # 5분 동안 유지, 읽을 때마다 연장
                system = blocks
            # 최신 Claude 모델은 temperature를 받지 않아요 (보내면 오류). 다양성은 모델이 알아서 내요.
            body = {"model": self.model, "max_tokens": max_tokens or self.max_tokens, "system": system, "messages": messages}
            if effort or self.effort:
                body["output_config"] = {"effort": effort or self.effort}
            if not tools:
                data = self.anthropic(body, timeout=120 if max_tokens else 60, purpose=purpose)
                return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
            body["tools"] = tools
            body["messages"] = msgs = list(messages)
            content: list[dict] = []
            for _ in range(3):  # 검색이 길어지면 서버가 잠시 멈추고(pause_turn) 이어서 하라고 한다
                data = self.anthropic(body, timeout=90, purpose=purpose)
                part = data.get("content") or []
                content += part
                if data.get("stop_reason") != "pause_turn":
                    break
                msgs.append({"role": "assistant", "content": part})
            self.last_searches = sum(1 for b in content if b.get("type") == "server_tool_use")
            # 검색 전에 "찾아볼게" 같은 혼잣말이 섞일 수 있어서, 마지막 검색 결과 뒤의 글만 대답으로 쓴다
            last = max((i for i, b in enumerate(content) if b.get("type", "").endswith("_tool_result")), default=-1)
            return "".join(b.get("text", "") for b in content[last + 1:] if b.get("type") == "text").strip()
        if self.provider == "openai_compatible":
            if self.missing_key:
                raise LLMError(self.missing_key)
            if isinstance(system, (list, tuple)):
                system = "\n\n".join(t for t in system if t)
            headers = {"authorization": f"Bearer {self.api_key}"} if self.api_key else {}
            data = _post(self.base_url.rstrip("/") + "/chat/completions", headers,
                         {"model": self.model, "max_tokens": max(max_tokens or 0, self.max_tokens), "temperature": self.temperature,
                          "messages": [{"role": "system", "content": system}, *messages], **self.extra})
            u = data.get("usage") or {}
            self._record(purpose, self.model, u.get("prompt_tokens", 0), u.get("completion_tokens", 0), 0, 0, 0)
            return (data["choices"][0]["message"]["content"] or "").strip()
        raise LLMError(f"알 수 없는 provider: {self.provider}")

    def anthropic(self, body: dict, timeout: int = 60, purpose: str = "기타") -> dict:
        """Claude API를 그대로 부른다. 안전 필터로 거절되면 LLMError. 쓴 양과 비용을 기록한다."""
        if self.provider != "anthropic":
            raise LLMError("웹 검색과 사실 확인은 Claude(anthropic)로 연결했을 때만 돼요.")
        if self.missing_key:
            raise LLMError(self.missing_key)
        data = _post("https://api.anthropic.com/v1/messages",
                     {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}, body, timeout)
        u = data.get("usage") or {}
        self._record(purpose, body.get("model", self.model), u.get("input_tokens", 0), u.get("output_tokens", 0),
                     u.get("cache_read_input_tokens", 0) or 0, u.get("cache_creation_input_tokens", 0) or 0,
                     (u.get("server_tool_use") or {}).get("web_search_requests", 0) or 0)
        if data.get("stop_reason") == "refusal":
            raise LLMError("AI가 이 요청에는 답하지 않았어요 (안전 필터).")
        return data

    def cost(self, inp: int, out: int, cache_read: int, cache_write: int, searches: int) -> float:
        """config의 prices(100만 토큰당 달러)로 계산한 대략의 비용(달러)."""
        p = self.prices
        return (inp * p.get("input", 0) + out * p.get("output", 0) + cache_read * p.get("cache_read", 0)
                + cache_write * p.get("cache_write", 0)) / 1_000_000 + searches * p.get("web_search_per_1000", 0) / 1000

    def _record(self, purpose, model, inp, out, cache_read, cache_write, searches) -> None:
        if self.on_usage:
            try:
                self.on_usage(purpose, model, inp, out, cache_read, cache_write, searches,
                              self.cost(inp, out, cache_read, cache_write, searches))
            except Exception:
                pass  # 기록 실패로 방송이 멈추면 안 된다
