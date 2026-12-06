"""힙합 앨범 저장소: 발매 정보(자동 수집 + 직접 추가)와 하루의 감상.

- 발매 정보: MusicBrainz(무료 공개 음악 DB)에서 매일 모으고, 빠진 앨범은 직접 추가한다.
- 감상: listen 명령으로 운영자가 준 재료(음원 분석, 뮤비 장면, 메모, 가사)를 보고 하루가 직접 생각해서 만든다.
  가사 원문과 음원 파일은 저장하지 않는다. 하루의 감상과 해석만 남긴다.

채팅에 가수나 앨범 이름이 나오면 find_in_chat()이 관련 앨범을 골라 AI에게 판단 재료로 넘긴다.
"""
from __future__ import annotations

import json
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

from .prompt import josa
from .retriever import norm

SCHEMA = """
CREATE TABLE IF NOT EXISTS releases (
    id TEXT PRIMARY KEY,                  -- mb:<MusicBrainz ID> 또는 manual:<번호>
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    release_date TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT '',        -- Album / EP / Single
    source TEXT NOT NULL DEFAULT '',      -- musicbrainz / manual
    added_ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS impressions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    release_id TEXT NOT NULL,
    track TEXT NOT NULL DEFAULT '',       -- 비어 있으면 앨범 전체에 대한 감상
    impression TEXT NOT NULL,             -- 하루가 느낀 것
    lyrics_note TEXT NOT NULL DEFAULT '', -- 하루의 가사 해석 (가사 원문은 저장하지 않음)
    analysis TEXT NOT NULL DEFAULT '',    -- 음원 분석 요약
    ts TEXT NOT NULL
);
"""

MB_URL = "https://musicbrainz.org/ws/2/release-group"
# MusicBrainz는 프로그램 이름을 User-Agent로 밝히라고 요구한다 (개인정보는 넣지 않음)
MB_HEADERS = {"User-Agent": "vstreamer-brain/0.1 (personal hobby project)", "Accept": "application/json"}
HIPHOP_TAGS = ["hip hop", "hip-hop", "rap", "korean hip hop", "k-hip hop", "k-rap", "trap", "boom bap"]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class MusicStore:
    def __init__(self, conn: sqlite3.Connection, aliases_path: Path | None = None):
        self.conn = conn
        self.conn.executescript(SCHEMA)
        self._cache: list[dict] | None = None
        # 가수 별명 사전 (persona/artist_aliases.yaml): norm(가수 이름) → [norm(별명), ...]
        self.aliases: dict[str, list[str]] = {}
        if aliases_path and aliases_path.exists():
            raw = yaml.safe_load(aliases_path.read_text(encoding="utf-8")) or {}
            for artist, names in raw.items():
                self.aliases[norm(artist)] = [norm(n) for n in names or [] if norm(n)]

    def _canonical(self, text: str) -> list[str]:
        """별명으로 검색했을 때 원래 가수 이름(norm)들."""
        t = norm(text)
        return [a for a, names in self.aliases.items() if t and (t in names or any(t == n for n in names))]

    # ---------- 저장 ----------
    def upsert(self, rid: str, artist: str, title: str, release_date: str = "", kind: str = "",
               source: str = "manual") -> bool:
        """새로 저장했으면 True, 이미 있으면 False."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO releases(id, artist, title, release_date, kind, source, added_ts) "
            "VALUES (?,?,?,?,?,?,?)", (rid, artist, title, release_date, kind, source, _now()))
        self.conn.commit()
        if cur.rowcount:
            self._cache = None
        return bool(cur.rowcount)

    def add_manual(self, artist: str, title: str, release_date: str = "", kind: str = "") -> str:
        n = self.conn.execute("SELECT COUNT(*) FROM releases WHERE source='manual'").fetchone()[0] + 1
        rid = f"manual:{n}"
        while not self.upsert(rid, artist, title, release_date, kind, "manual"):
            n += 1
            rid = f"manual:{n}"
        return rid

    def add_impression(self, release_id: str, track: str, impression: str,
                       lyrics_note: str = "", analysis: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO impressions(release_id, track, impression, lyrics_note, analysis, ts) VALUES (?,?,?,?,?,?)",
            (release_id, track, impression, lyrics_note, analysis, _now()))
        self.conn.commit()
        self._cache = None
        return cur.lastrowid

    # ---------- 찾기 ----------
    def search(self, text: str, limit: int = 30) -> list[sqlite3.Row]:
        like = f"%{text.strip()}%"
        rows = self.conn.execute(
            "SELECT r.*, (SELECT COUNT(*) FROM impressions i WHERE i.release_id=r.id) AS heard FROM releases r "
            "WHERE r.artist LIKE ? OR r.title LIKE ? ORDER BY r.release_date DESC LIMIT ?",
            (like, like, limit)).fetchall()
        canon = self._canonical(text)
        if canon:  # '비기'로 검색하면 'The Notorious B.I.G.' 음반도 찾기
            seen = {r["id"] for r in rows}
            extra = [r for r in self.conn.execute(
                "SELECT r.*, (SELECT COUNT(*) FROM impressions i WHERE i.release_id=r.id) AS heard FROM releases r "
                "ORDER BY r.release_date DESC").fetchall() if norm(r["artist"]) in canon and r["id"] not in seen]
            rows = (list(rows) + extra)[:limit]
        return rows

    def get(self, rid: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM releases WHERE id=?", (rid,)).fetchone()

    def impressions(self, rid: str) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM impressions WHERE release_id=? ORDER BY id", (rid,)).fetchall()

    def _all(self) -> list[dict]:
        if self._cache is None:
            rows = self.conn.execute("SELECT * FROM releases ORDER BY release_date DESC").fetchall()
            self._cache = []
            for r in rows:
                a = norm(r["artist"])
                self._cache.append({**dict(r), "_a": a, "_t": norm(r["title"]),
                                    "_names": [a] + self.aliases.get(a, [])})
        return self._cache

    def find_in_chat(self, chat: str, limit: int = 3) -> list[dict]:
        """채팅에 앨범 제목이나 가수 이름이 들어 있으면 그 앨범들을 돌려준다 (제목이 맞은 것 먼저)."""
        c = norm(chat)
        if len(c) < 2:
            return []
        long_enough = lambda s: len(s) >= 3 or (len(s) == 2 and any("가" <= ch <= "힣" for ch in s))
        by_title = [r for r in self._all() if long_enough(r["_t"]) and r["_t"] in c]
        by_artist = [r for r in self._all() if r not in by_title
                     and any(long_enough(n) and n in c for n in r["_names"])]
        picked = (by_title + by_artist)[:limit]
        for r in picked:
            r["impressions"] = [dict(i) for i in self.impressions(r["id"])]
        return picked

    def prompt_section(self, chat: str, name: str) -> str:
        found = self.find_in_chat(chat)
        if not found:
            return ""
        lines = []
        for r in found:
            head = f"{r['artist']} - {r['title']} ({r['release_date'] or '발매일 모름'}, {r['kind'] or '음반'})"
            if not r["impressions"]:
                lines.append(f"{head}: 발매된 건 알지만 아직 제대로 들어보지 못했다. "
                             "들은 척하지 말고 솔직하게 말하고, 시청자의 감상을 궁금해한다")
                continue
            for i in r["impressions"]:
                what = f"'{i['track']}'" if i["track"] else "앨범 전체"
                s = f"{head} {what} → {name}의 감상: {i['impression']}"
                if i["lyrics_note"]:
                    s += f" / 가사 해석: {i['lyrics_note']}"
                lines.append(s)
        who = josa(name, "이/가")
        return (f"[{who} 아는 힙합 음반 — 감상은 {who} 직접 들어보고 느낀 것. 그대로 읽지 말고 대화에 맞게 녹여라]\n"
                + "\n".join(f"- {l}" for l in lines)
                + "\n- 여기 없는 음반은 아직 모르는 것이다. 아는 척하지 않는다.")

    # ---------- MusicBrainz 자동 수집 ----------
    def fetch_musicbrainz(self, days: int = 14, kinds: tuple[str, ...] = ("album", "ep"),
                          log=print) -> tuple[int, int]:
        """최근 days일 동안 발매된 힙합 음반을 모은다. (새로 저장한 수, 살펴본 수)를 돌려준다.

        새 음반은 발매 직후엔 장르 태그가 안 달린 경우가 많아서, 매일 최근 2주를 다시 훑는다.
        """
        end = date.today()
        start = end - timedelta(days=days)
        tags = " OR ".join(f'tag:"{t}"' for t in HIPHOP_TAGS)
        types = " OR ".join(f"primarytype:{k}" for k in kinds)
        query = f"firstreleasedate:[{start.isoformat()} TO {end.isoformat()}] AND ({tags}) AND ({types})"
        new = seen = offset = 0
        while True:
            url = MB_URL + "?" + urllib.parse.urlencode({"query": query, "fmt": "json", "limit": 100, "offset": offset})
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=MB_HEADERS), timeout=30) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except (urllib.error.URLError, TimeoutError) as e:
                log(f"   MusicBrainz에 연결하지 못했어요: {e}")
                break
            groups = data.get("release-groups") or []
            for g in groups:
                artist = "".join(a.get("name", "") + a.get("joinphrase", "") for a in g.get("artist-credit") or [])
                if self.upsert(f"mb:{g['id']}", artist.strip(), g.get("title", ""),
                               g.get("first-release-date", ""), g.get("primary-type", ""), "musicbrainz"):
                    new += 1
                    log(f"   + {artist.strip()} - {g.get('title', '')} ({g.get('first-release-date', '')})")
            seen += len(groups)
            offset += len(groups)
            if not groups or offset >= int(data.get("count", 0)):
                break
            time.sleep(1.1)  # MusicBrainz 규칙: 1초에 한 번까지만
        return new, seen
