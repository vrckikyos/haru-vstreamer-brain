"""하루 아바타 연결 — 자동 리깅 화면(auto_rig)에 표정과 말하기를 보낸다.

화면(auto_rig.py)이 켜져 있으면 하루가 대답할 때마다:
  · 대답 내용으로 표정을 고르고 (웃음 · 신남 · 삐짐 · 놀람 · 슬픔 · 부끄)
  · 목소리 파일이 있으면 그 소리에 맞춰, 없으면 글자 수만큼 입을 움직인다.
화면이 꺼져 있으면 아무 일도 안 하고 넘어간다 (방송 연습이 멈추지 않게).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

EXPRESSIONS = ("neutral", "smile", "excited", "pout", "surprised", "sad", "shy")

# 하루 대답 속 단어 → 표정. 위에 있을수록 먼저 (하루 설정: 놀리면 삐짐, 힙합엔 신남, 모르던 지구 문화엔 놀람)
EXPRESSION_RULES = [
    ("pout", r"삐진|삐졌|삐질|흥[!~.]|이뻐만 해|놀리지"),
    ("surprised", r"거짓말[!?]|안 믿겨|대단한데|헐[!.~ ]|진짜요?\?|에엥|어머"),
    ("sad", r"힘들었|속상|슬프|토닥|괜찮아요\?|괜찮아\?|마음이 아|미안해요|미안해"),
    ("shy", r"부끄|쑥스|사랑해|팬분들과 연애|매력적|예쁘다니|이쁘다니"),
    ("excited", r"힙합|비기|투팍|랩|라임|비트|신나|최고|대박|ㅋㅋ|!!"),
    ("smile", r"하하이|하바이|고마워|감사|좋아|반가워|환영|새로운 별|[~♥❤]"),
]


def guess_expression(text: str) -> str:
    """하루가 한 말을 보고 표정을 고른다. 아무것도 안 걸리면 기본 표정."""
    for name, pattern in EXPRESSION_RULES:
        if re.search(pattern, text or ""):
            return name
    return "neutral"


def talk_seconds(text: str) -> float:
    """목소리 파일이 없을 때 입을 움직일 시간. 한국어는 1초에 7글자쯤 말함."""
    n = len(re.sub(r"\s", "", text or ""))
    return round(min(20.0, max(0.8, n / 7)), 1) if n else 0.0


class Avatar:
    def __init__(self, cfg: dict | None):
        cfg = cfg or {}
        self.enabled = bool(cfg.get("enabled", False))
        self.url = str(cfg.get("url", "http://127.0.0.1:8765")).rstrip("/")
        self.timeout = float(cfg.get("timeout", 0.5))
        self.connected: bool | None = None  # 마지막으로 보냈을 때 화면이 켜져 있었는지

    def send(self, expression: str | None = None, seconds: float | None = None,
             audio: str | None = None, hold: float | None = None, text: str | None = None) -> bool:
        """화면에 명령을 보낸다. 화면이 꺼져 있거나 끈 설정이면 False (오류를 내지 않음)."""
        if not self.enabled:
            return False
        body = {k: v for k, v in {"expression": expression, "seconds": seconds,
                                   "audio": audio, "hold": hold, "text": text}.items() if v is not None}
        if not body:
            return False
        req = urllib.request.Request(self.url + "/api/avatar", data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as res:
                self.connected = json.loads(res.read().decode("utf-8")).get("ok", False)
        except (urllib.error.URLError, OSError, ValueError):
            self.connected = False
        return bool(self.connected)

    def react(self, text: str, audio: str | None = None) -> bool:
        """하루가 말할 때 부른다: 표정 + 말하기(목소리 파일이 있으면 그 소리로)."""
        if not text:
            return False
        secs = None if audio else talk_seconds(text)
        hold = (secs or talk_seconds(text)) + 3
        return self.send(guess_expression(text), seconds=secs, audio=audio, hold=hold,
                         text=None if audio else text[:300])
