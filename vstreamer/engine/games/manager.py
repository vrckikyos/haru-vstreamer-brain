"""게임 진행자: 채팅에서 게임 명령을 알아듣고, 진행 중인 게임에 채팅을 넘기고, 방송 화면 파일을 쓴다.

화면 파일(기본: overlay/game.txt)을 OBS의 '텍스트(GDI+) → 파일에서 읽기'로 띄우면
보드판, 문제, 점수가 방송 화면에 실시간으로 나온다.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from .base import GameResult
from .boards import BOARD_GAMES
from .chat_games import CHAT_GAMES

HELP = ("채팅 게임: !끝말잇기 !초성퀴즈 !힙합퀴즈 !밸런스 !스무고개\n"
        "대결 게임: !체스 !오목 !바둑 !장기 (명령을 친 사람이 하루와 대결)\n"
        "그만하기: !게임끝")


class GameManager:
    def __init__(self, llm, persona, overlay_file: str | Path | None):
        self.llm = llm
        me = persona.identity
        sp = me.get("speech_style") or {}
        self.persona_line = (f"너는 버추얼 스트리머 '{me.get('name', '하루')}'다. {me.get('one_line', '')} "
                             f"말투: {sp.get('tone', '')}").strip()
        self.data_dir = persona.dir / "games"
        self.overlay = Path(overlay_file) if overlay_file else None
        self.active = None

    def _write(self, text: str) -> None:
        if self.overlay:
            self.overlay.parent.mkdir(parents=True, exist_ok=True)
            self.overlay.write_text(text, encoding="utf-8")

    def _load(self, fname: str) -> dict:
        return yaml.safe_load((self.data_dir / fname).read_text(encoding="utf-8")) or {}

    def handle(self, viewer: str, chat: str) -> GameResult | None:
        c = chat.strip()
        if c in ("!게임", "!게임목록"):
            now = f"지금은 {self.active.name} 중이다. " if self.active else ""
            return GameResult(note=f"{now}시청자가 할 수 있는 게임을 물어봤다. 화면에 목록을 띄웠으니 신나게 소개한다.",
                              display=HELP)
        key = c[1:] if c.startswith("!") else ""
        if key in CHAT_GAMES or key in BOARD_GAMES:
            if self.active:
                return GameResult(note=f"{viewer}가 {key}을(를) 하자고 했지만 지금은 {self.active.name} 중이다. "
                                       "끝나고 하자고 말하고, 그만하려면 '!게임끝'이라고 알려준다.")
            if key in CHAT_GAMES:
                cls, fname = CHAT_GAMES[key]
                self.active = cls(self._load(fname), self.llm)
            else:
                try:
                    self.active = BOARD_GAMES[key](self.llm, self.persona_line)
                except ImportError:
                    return GameResult(note="체스 프로그램이 설치되지 않아서 지금은 체스를 할 수 없다고 미안해한다.",
                                      flags=["게임:체스 라이브러리 없음"])
            r = self.active.start(viewer)
            r.flags.append(f"게임 시작:{key}")
            return self._done(r)
        if c == "!게임끝":
            if not self.active:
                return None
            name = self.active.name
            board = getattr(self.active, "score_board", lambda: "")()
            r = GameResult(note=f"{viewer}의 요청으로 {name}을(를) 마쳤다. {board} 같이 놀아줘서 고맙다고 한다.",
                           display=f"[{name}] 끝! {board}", ended=True, flags=[f"게임 끝:{name}"])
            return self._done(r)
        if self.active:
            r = self.active.on_chat(viewer, c)
            if r:
                return self._done(r)
        return None

    def _done(self, r: GameResult) -> GameResult:
        if r.display:
            self._write(r.display)
        if r.ended:
            self.active = None
        return r
