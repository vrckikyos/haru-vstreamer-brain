"""방송 진행: 방종인사 + 딜레이만큼 기다렸다가 OBS 방송 끄기.

방송 프로그램에서는 end_stream(brain, speak=tts_speak) 하나만 부르면 된다.
speak는 말을 '다 끝낼 때까지' 기다리는 함수여야 한다. 그 뒤부터 대기 시간을 센다.
"""
from __future__ import annotations

import os
import time
from datetime import date
from typing import Callable

from .prompt import josa


def days_on_earth(arrival_date: str, today: date | None = None) -> int | None:
    """지구에 온 날을 1일째로 센다. 날짜가 비어 있거나 틀리면 None."""
    try:
        start = date.fromisoformat(str(arrival_date).strip())
    except ValueError:
        return None
    return ((today or date.today()) - start).days + 1


def farewell_text(brain) -> str:
    """방종인사. 이 문장은 매번 똑같이 꼭 말한다 (AI가 바꾸지 않음)."""
    name = brain.persona.identity.get("name", "하루")
    n = days_on_earth((brain.cfg.get("stream") or {}).get("arrival_date", ""))
    day = f"{n}일째" if n else "n일째"
    return f"하바이~ {josa(name, '이/가')} 지구에 온 지 {day}! 오늘도 고마워, 우리 또 보자!"


def stop_obs_stream(cfg: dict) -> str:
    """OBS 방송을 끈다. 결과를 사람이 읽을 문장으로 돌려준다."""
    obs = cfg.get("obs") or {}
    if not obs.get("enabled"):
        return "OBS 자동 종료가 꺼져 있어요 (config.yaml의 obs.enabled). OBS에서 직접 방송을 꺼주세요."
    try:
        import obsws_python as obsws
    except ImportError:
        return "obsws-python이 설치되지 않았어요: pip install obsws-python"
    pw_env = obs.get("password_env", "")
    try:
        client = obsws.ReqClient(host=obs.get("host", "localhost"), port=int(obs.get("port", 4455)),
                                 password=os.environ.get(pw_env, "") if pw_env else "", timeout=5)
        client.stop_stream()
    except Exception as e:  # 연결 실패, 비밀번호 틀림, 이미 꺼짐 등
        return f"OBS 방송을 끄지 못했어요: {e}  → OBS에서 직접 꺼주세요."
    return "OBS 방송을 껐어요."


def end_stream(brain, speak: Callable[[str], None] | None = None,
               wait: float | None = None, use_obs: bool = True,
               on_tick: Callable[[int], None] | None = None) -> tuple[str, str]:
    """방종인사 → (말이 끝난 뒤) 대기 → OBS 방송 종료. (인사말, OBS 결과)를 돌려준다."""
    text = farewell_text(brain)
    if speak:
        speak(text)
    if wait is None:
        wait = float((brain.cfg.get("stream") or {}).get("end_wait_seconds", 10))
    for left in range(int(wait), 0, -1):
        if on_tick:
            on_tick(left)
        time.sleep(1)
    time.sleep(wait - int(wait))
    result = stop_obs_stream(brain.cfg) if use_obs else "OBS 자동 종료를 건너뛰었어요."
    return text, result
