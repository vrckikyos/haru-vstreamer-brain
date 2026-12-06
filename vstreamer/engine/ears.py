"""하루의 '귀': 유튜브 URL이나 음원/뮤비 파일을 듣고 보고 '청취 노트'를 만든다.

Claude는 소리를 듣지 못하기 때문에, 오디오와 영상을 이해하는 Google Gemini API를 귀로 쓴다.
- 유튜브 URL: Gemini가 공식으로 지원하는 기능이라 영상을 내려받지 않는다 (공개 영상만 가능).
- 파일(mp3, mp4 등): Gemini에 올려서 듣게 한다. 파일은 Google 서버에 잠시 올라갔다가 자동으로 지워진다.

여기서 나온 청취 노트는 '객관적인 재료'일 뿐이고,
감상("나는 이렇게 느꼈어")은 하루의 두뇌(listen 명령)가 이 노트를 보고 직접 생각해서 만든다.
외부 라이브러리 없이 표준 기능(urllib)만 쓴다.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://generativelanguage.googleapis.com"
INLINE_LIMIT = 15 * 1024 * 1024  # 이보다 큰 파일은 Files API로 올린다

YOUTUBE_RE = re.compile(r"^https?://(www\.|m\.|music\.)?(youtube\.com/(watch\?|shorts/|live/)|youtu\.be/)")

LISTEN_PROMPT = """이 음악(또는 뮤직비디오)을 처음부터 끝까지 듣고 보고, 한국어로 '청취 노트'를 써줘.
감상문이 아니라, 다른 사람이 이 곡을 상상할 수 있게 하는 객관적인 관찰 메모야.

1. 비트와 사운드: 템포 느낌(대략 BPM), 스타일(붐뱁, 트랩, 드릴, 재즈힙합 등), 눈에 띄는 악기·샘플·베이스·드럼
2. 랩과 보컬: 목소리 톤, 플로우, 라임 스타일, 훅/후렴의 특징, 피처링이 있으면 차이
3. 곡의 흐름: 시작, 전개, 분위기가 바뀌는 지점
4. 가사의 주제와 메시지: 무엇에 대한 이야기인지 요약. 가사 원문은 옮겨 적지 말고, 인용은 짧은 표현 몇 단어까지만
5. 뮤직비디오가 있다면: 주요 장면, 색감, 연출, 가사와의 연결
6. 전체 분위기를 한 줄로

확실하지 않은 건 추측이라고 표시하고, 들리지 않는 건 지어내지 마.{hint}"""


class EarsError(RuntimeError):
    pass


def is_youtube(src: str) -> bool:
    return bool(YOUTUBE_RE.match(src.strip()))


def _request(url: str, headers: dict, data: bytes | None = None, method: str = "POST",
             timeout: int = 300) -> tuple[dict, dict]:
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return (json.loads(body) if body.strip() else {}), dict(resp.headers)
    except urllib.error.HTTPError as e:
        raise EarsError(f"Gemini 오류 {e.code}: {e.read().decode('utf-8', 'ignore')[:300]}") from e
    except urllib.error.URLError as e:
        raise EarsError(f"Gemini에 연결할 수 없어요: {e.reason}") from e


class Ears:
    def __init__(self, cfg: dict):
        self.model = cfg.get("model", "")
        key_env = cfg.get("api_key_env", "GEMINI_API_KEY")
        self.api_key = os.environ.get(key_env, "")
        self.key_env = key_env

    def _check(self) -> None:
        if not self.api_key:
            raise EarsError(f"Gemini API 키가 없어요. 환경변수 {self.key_env} 에 키를 넣어주세요.")
        if not self.model:
            raise EarsError("config.yaml의 ears.model 에 Gemini 모델 이름을 적어주세요.")

    def listen(self, src: str, hint: str = "") -> str:
        """유튜브 URL 또는 파일 경로를 받아 청취 노트를 돌려준다."""
        self._check()
        if is_youtube(src):
            media = {"file_data": {"file_uri": src.strip()}}
        else:
            media = self._file_part(Path(src.strip().strip('"')))
        prompt = LISTEN_PROMPT.format(hint=f"\n\n참고: {hint}" if hint else "")
        body = {"contents": [{"parts": [media, {"text": prompt}]}]}
        data, _ = _request(f"{API}/v1beta/models/{self.model}:generateContent",
                           {"x-goog-api-key": self.api_key, "content-type": "application/json"},
                           json.dumps(body).encode("utf-8"))
        parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            reason = (data.get("candidates") or [{}])[0].get("finishReason") or data.get("promptFeedback")
            raise EarsError(f"청취 노트를 받지 못했어요 ({reason}). 비공개 영상이거나 지원되지 않는 파일일 수 있어요.")
        return text

    # ---------- 파일 올리기 ----------
    def _file_part(self, path: Path) -> dict:
        if not path.is_file():
            raise EarsError(f"파일을 찾을 수 없어요: {path}")
        mime = mimetypes.guess_type(path.name)[0] or ""
        if not mime.startswith(("audio/", "video/")):
            raise EarsError(f"음원이나 영상 파일이 아니에요: {path.name}")
        raw = path.read_bytes()
        if len(raw) <= INLINE_LIMIT and mime.startswith("audio/"):
            return {"inline_data": {"mime_type": mime, "data": base64.b64encode(raw).decode("ascii")}}
        return {"file_data": {"mime_type": mime, "file_uri": self._upload(path.name, mime, raw)}}

    def _upload(self, name: str, mime: str, raw: bytes) -> str:
        _, headers = _request(f"{API}/upload/v1beta/files", {
            "x-goog-api-key": self.api_key, "content-type": "application/json",
            "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(len(raw)), "X-Goog-Upload-Header-Content-Type": mime,
        }, json.dumps({"file": {"display_name": name}}).encode("utf-8"))
        upload_url = next((v for k, v in headers.items() if k.lower() == "x-goog-upload-url"), None)
        if not upload_url:
            raise EarsError("파일 올리기를 시작하지 못했어요.")
        info, _ = _request(upload_url, {"Content-Length": str(len(raw)), "X-Goog-Upload-Offset": "0",
                                        "X-Goog-Upload-Command": "upload, finalize"}, raw)
        f = info.get("file") or {}
        # 영상은 Gemini가 처리할 시간이 필요하다
        for _ in range(60):
            if f.get("state") in (None, "ACTIVE"):
                break
            if f.get("state") == "FAILED":
                raise EarsError("Gemini가 파일을 처리하지 못했어요.")
            time.sleep(5)
            f, _ = _request(f"{API}/v1beta/{f['name']}", {"x-goog-api-key": self.api_key}, method="GET")
        if f.get("state") not in (None, "ACTIVE"):
            raise EarsError("Gemini가 파일을 처리하는 데 너무 오래 걸려요. 잠시 뒤 다시 해보세요.")
        if not f.get("uri"):
            raise EarsError("파일을 올렸지만 주소를 받지 못했어요.")
        return f["uri"]
