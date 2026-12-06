"""방송 중에 계속 쌓이는 것들: 시청자 기억, 채팅/답변 기록.

성격(persona/*.yaml)은 사람이 직접 가르치는 것이고,
여기(runtime.db)는 방송을 하면서 저절로 쌓이는 경험이다.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS viewers (
    name TEXT PRIMARY KEY,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    visits INTEGER NOT NULL DEFAULT 1,
    chat_count INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT ''          -- 이 시청자에 대해 기억할 것
);
CREATE TABLE IF NOT EXISTS chat_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    viewer TEXT NOT NULL,
    chat TEXT NOT NULL,
    reply TEXT NOT NULL,
    recalled TEXT NOT NULL DEFAULT '[]',     -- 답할 때 떠올린 항목 ID
    flags TEXT NOT NULL DEFAULT '[]',        -- 안전 필터 기록
    rating TEXT,                              -- good / bad (review로 매김)
    correction TEXT
);
CREATE TABLE IF NOT EXISTS song_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    viewer TEXT NOT NULL,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    song_key TEXT NOT NULL,                  -- 같은 곡 묶기용 (띄어쓰기/대소문자 무시)
    status TEXT NOT NULL DEFAULT 'waiting',  -- waiting(대기) / done(커버 완료) / skip(안 하기로)
    memo TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS diss_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    viewer TEXT NOT NULL,
    chat TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending(확인 대기) / ready(준비 완료) / done(실행함) / rejected(거절)
    direction TEXT NOT NULL DEFAULT '',      -- 운영자가 정한 방향 (무엇을, 어떤 톤으로, 어디까지)
    verse TEXT NOT NULL DEFAULT ''           -- 운영자가 승인한 디스 가사
);
CREATE TABLE IF NOT EXISTS content_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    viewer TEXT NOT NULL,
    chat TEXT NOT NULL,
    content TEXT NOT NULL,                   -- 시청자가 해달라고 한 것 (한 줄)
    status TEXT NOT NULL DEFAULT 'waiting',  -- waiting(대기) / done(했음) / skip(안 하기로)
    memo TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS raps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    viewer TEXT NOT NULL,
    chat TEXT NOT NULL,                      -- 시청자가 한 부탁
    kind TEXT NOT NULL,                      -- 훅 / 벌스 / 가사
    bars INTEGER NOT NULL,
    lyrics TEXT NOT NULL,                    -- 하루가 직접 쓴 가사 (하루의 창작물)
    keep INTEGER NOT NULL DEFAULT 0          -- 1이면 운영자가 마음에 들어서 표시한 것
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS learn_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    viewer TEXT NOT NULL,
    chat TEXT NOT NULL,
    content TEXT NOT NULL,                   -- 시청자에게 배운 것 (하루가 정리한 한 줄)
    status TEXT NOT NULL DEFAULT 'pending',  -- pending(대기) / approved(지식이 됨) / wrong(틀린 정보) / rejected(버림)
    note TEXT NOT NULL DEFAULT ''            -- 사실 확인 결과 (판정, 근거, 출처)
);
CREATE TABLE IF NOT EXISTS api_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    purpose TEXT NOT NULL,                   -- 대화 / 게임 / 사실확인 / 감상 / 디스 ...
    model TEXT NOT NULL,
    input INTEGER NOT NULL,                  -- 캐시 안 된 입력 토큰
    output INTEGER NOT NULL,                 -- 출력 토큰 (생각한 것 포함)
    cache_read INTEGER NOT NULL,             -- 캐시에서 싸게 읽은 토큰
    cache_write INTEGER NOT NULL,            -- 캐시에 새로 저장한 토큰
    searches INTEGER NOT NULL,               -- 웹 검색 횟수
    cost REAL NOT NULL                       -- 대략의 비용 (달러, config의 prices 기준)
);
"""


def song_key(artist: str, title: str) -> str:
    return "".join(artist.lower().split()) + "|" + "".join(title.lower().split())

NEW_SESSION_HOURS = 3  # 이 시간 넘게 안 보였으면 '새로 방문'으로 센다


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class MemoryDB:
    def __init__(self, path: str | Path, scratch: bool = False):
        """scratch=True: 진짜 runtime.db를 메모리에 복사해서 쓴다. 무엇을 해도 진짜 파일은 그대로 (테스트 모드)."""
        if scratch:
            self.conn = sqlite3.connect(":memory:")
            if Path(path).exists():
                src = sqlite3.connect(str(path))
                src.backup(self.conn)
                src.close()
        else:
            self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(learn_candidates)")}
        if "note" not in cols:  # 예전 버전에서 만든 runtime.db 호환
            self.conn.execute("ALTER TABLE learn_candidates ADD COLUMN note TEXT NOT NULL DEFAULT ''")
            self.conn.commit()

    # ---------- 시청자 ----------
    def touch_viewer(self, name: str) -> dict:
        """채팅이 올 때마다 호출. 처음 왔는지, 오랜만인지 알려준다."""
        row = self.conn.execute("SELECT * FROM viewers WHERE name=?", (name,)).fetchone()
        t = now()
        if row is None:
            self.conn.execute(
                "INSERT INTO viewers(name, first_seen, last_seen, visits, chat_count) VALUES (?,?,?,1,1)",
                (name, t, t))
            self.conn.commit()
            return {"name": name, "status": "first_time", "visits": 1, "notes": ""}
        gap_h = (datetime.now() - datetime.fromisoformat(row["last_seen"])).total_seconds() / 3600
        visits = row["visits"] + (1 if gap_h >= NEW_SESSION_HOURS else 0)
        self.conn.execute("UPDATE viewers SET last_seen=?, visits=?, chat_count=chat_count+1 WHERE name=?",
                          (t, visits, name))
        self.conn.commit()
        if gap_h >= 24 * 7:
            status = "long_time_no_see"
        elif gap_h >= NEW_SESSION_HOURS:
            status = "returning"
        else:
            status = "chatting"
        return {"name": name, "status": status, "visits": visits, "notes": row["notes"],
                "days_away": int(gap_h // 24)}

    def add_viewer_note(self, name: str, note: str) -> None:
        row = self.conn.execute("SELECT notes FROM viewers WHERE name=?", (name,)).fetchone()
        if row is None:
            t = now()
            self.conn.execute("INSERT INTO viewers(name, first_seen, last_seen, visits, chat_count, notes)"
                              " VALUES (?,?,?,0,0,?)", (name, t, t, note))
        else:
            notes = (row["notes"] + "\n" + note).strip()
            self.conn.execute("UPDATE viewers SET notes=? WHERE name=?", (notes, name))
        self.conn.commit()

    def viewer_recent_chats(self, name: str, limit: int = 3) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT chat, reply, ts FROM chat_log WHERE viewer=? ORDER BY id DESC LIMIT ?",
            (name, limit)).fetchall()[::-1]

    # ---------- 채팅 기록 ----------
    def log(self, viewer: str, chat: str, reply: str, recalled: list[str], flags: list[str]) -> int:
        cur = self.conn.execute(
            "INSERT INTO chat_log(ts, viewer, chat, reply, recalled, flags) VALUES (?,?,?,?,?,?)",
            (now(), viewer, chat, reply, json.dumps(recalled, ensure_ascii=False),
             json.dumps(flags, ensure_ascii=False)))
        self.conn.commit()
        return cur.lastrowid

    def recent(self, limit: int = 6) -> list[sqlite3.Row]:
        """방금 전 방송 흐름 (다른 시청자 채팅 포함)."""
        return self.conn.execute(
            "SELECT viewer, chat, reply FROM chat_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()[::-1]

    def unrated(self, limit: int = 20) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM chat_log WHERE rating IS NULL ORDER BY id DESC LIMIT ?", (limit,)).fetchall()[::-1]

    def rate(self, log_id: int, rating: str, correction: str | None = None) -> None:
        self.conn.execute("UPDATE chat_log SET rating=?, correction=? WHERE id=?",
                          (rating, correction, log_id))
        self.conn.commit()

    # ---------- 기타 저장값 ----------
    def get_meta(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute("INSERT INTO meta(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          (key, value))
        self.conn.commit()

    def remove_viewer_note(self, name: str, note: str) -> bool:
        row = self.conn.execute("SELECT notes FROM viewers WHERE name=?", (name,)).fetchone()
        if row is None:
            return False
        lines = row["notes"].split("\n")
        if note not in lines:
            return False
        lines.remove(note)
        self.conn.execute("UPDATE viewers SET notes=? WHERE name=?", ("\n".join(lines).strip(), name))
        self.conn.commit()
        return True

    def logs_since(self, ts: str) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM chat_log WHERE ts>=? ORDER BY id", (ts,)).fetchall()

    # ---------- 콘텐츠 요청 ("이거 해줘") ----------
    def add_content_request(self, viewer: str, chat: str, content: str) -> int:
        cur = self.conn.execute("INSERT INTO content_requests(ts, viewer, chat, content) VALUES (?,?,?,?)",
                                (now(), viewer, chat, content))
        self.conn.commit()
        return cur.lastrowid

    def content_list(self, status: str | None = "waiting") -> list[sqlite3.Row]:
        if status:
            return self.conn.execute("SELECT * FROM content_requests WHERE status=? ORDER BY id", (status,)).fetchall()
        return self.conn.execute("SELECT * FROM content_requests ORDER BY id").fetchall()

    def set_content_status(self, rid: int, status: str, memo: str = "") -> bool:
        cur = self.conn.execute("UPDATE content_requests SET status=?, memo=? WHERE id=?", (status, memo, rid))
        self.conn.commit()
        return bool(cur.rowcount)

    def content_since(self, ts: str) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM content_requests WHERE ts>=? ORDER BY id", (ts,)).fetchall()

    # ---------- 하루가 쓴 랩 가사 ----------
    def add_rap(self, viewer: str, chat: str, kind: str, bars: int, lyrics: str) -> int:
        cur = self.conn.execute("INSERT INTO raps(ts, viewer, chat, kind, bars, lyrics) VALUES (?,?,?,?,?,?)",
                                (now(), viewer, chat, kind, bars, lyrics))
        self.conn.commit()
        return cur.lastrowid

    def raps(self, keep_only: bool = False, limit: int = 30) -> list[sqlite3.Row]:
        q = "SELECT * FROM raps" + (" WHERE keep=1" if keep_only else "") + " ORDER BY id DESC LIMIT ?"
        return self.conn.execute(q, (limit,)).fetchall()

    def get_rap(self, rid: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM raps WHERE id=?", (rid,)).fetchone()

    def keep_rap(self, rid: int, keep: bool = True) -> bool:
        cur = self.conn.execute("UPDATE raps SET keep=? WHERE id=?", (1 if keep else 0, rid))
        self.conn.commit()
        return bool(cur.rowcount)

    def raps_since(self, ts: str) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM raps WHERE ts>=? ORDER BY id", (ts,)).fetchall()

    # ---------- 디스전 신청 ----------
    def add_diss_request(self, viewer: str, chat: str) -> int:
        cur = self.conn.execute("INSERT INTO diss_requests(ts, viewer, chat) VALUES (?,?,?)", (now(), viewer, chat))
        self.conn.commit()
        return cur.lastrowid

    def diss_list(self, status: str | None = None) -> list[sqlite3.Row]:
        if status:
            return self.conn.execute("SELECT * FROM diss_requests WHERE status=? ORDER BY id", (status,)).fetchall()
        return self.conn.execute("SELECT * FROM diss_requests ORDER BY id DESC LIMIT 50").fetchall()

    def diss_get(self, did: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM diss_requests WHERE id=?", (did,)).fetchone()

    def diss_update(self, did: int, **fields) -> None:
        sets = ", ".join(f"{k}=?" for k in fields)
        self.conn.execute(f"UPDATE diss_requests SET {sets} WHERE id=?", (*fields.values(), did))
        self.conn.commit()

    # ---------- 시청자에게 배운 것 (승인 대기) ----------
    def add_candidate(self, viewer: str, chat: str, content: str) -> int:
        cur = self.conn.execute("INSERT INTO learn_candidates(ts, viewer, chat, content) VALUES (?,?,?,?)",
                                (now(), viewer, chat, content))
        self.conn.commit()
        return cur.lastrowid

    def pending_candidates(self, limit: int = 30, unchecked_only: bool = False) -> list[sqlite3.Row]:
        """승인 대기 후보. unchecked_only면 아직 사실 확인을 안 한 것만."""
        extra = " AND (note IS NULL OR note='')" if unchecked_only else ""
        return self.conn.execute(f"SELECT * FROM learn_candidates WHERE status='pending'{extra} ORDER BY id LIMIT ?",
                                 (limit,)).fetchall()

    def set_candidate(self, cid: int, status: str, note: str | None = None) -> None:
        if note is None:
            self.conn.execute("UPDATE learn_candidates SET status=? WHERE id=?", (status, cid))
        else:
            self.conn.execute("UPDATE learn_candidates SET status=?, note=? WHERE id=?", (status, note, cid))
        self.conn.commit()

    def candidates_since(self, ts: str) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM learn_candidates WHERE ts>=? ORDER BY id", (ts,)).fetchall()

    # ---------- 노래 신청 ----------
    def add_song_request(self, viewer: str, artist: str, title: str) -> dict:
        """신청을 저장하고, 이 곡이 지금까지 몇 번 신청됐는지와 상태를 돌려준다."""
        key = song_key(artist, title)
        prev = self.conn.execute(
            "SELECT status FROM song_requests WHERE song_key=? ORDER BY id DESC LIMIT 1", (key,)).fetchone()
        status = prev["status"] if prev else "waiting"
        cur = self.conn.execute(
            "INSERT INTO song_requests(ts, viewer, artist, title, song_key, status) VALUES (?,?,?,?,?,?)",
            (now(), viewer, artist, title, key, status))
        self.conn.commit()
        count = self.conn.execute("SELECT COUNT(*) FROM song_requests WHERE song_key=?", (key,)).fetchone()[0]
        return {"id": cur.lastrowid, "count": count, "status": status}

    def song_list(self, status: str | None = "waiting") -> list[sqlite3.Row]:
        """곡별로 묶은 신청 목록 (많이 신청된 곡이 위로)."""
        where = "WHERE status=?" if status else ""
        return self.conn.execute(
            f"SELECT MIN(id) AS id, artist, title, song_key, status, COUNT(*) AS cnt, "
            f"GROUP_CONCAT(DISTINCT viewer) AS viewers, MIN(ts) AS first_ts "
            f"FROM song_requests {where} GROUP BY song_key ORDER BY cnt DESC, first_ts",
            (status,) if status else ()).fetchall()

    def set_song_status(self, request_id: int, status: str, memo: str = "") -> int:
        """번호의 곡(같은 곡 신청 전부)의 상태를 바꾼다. 바뀐 신청 수를 돌려준다."""
        row = self.conn.execute("SELECT song_key FROM song_requests WHERE id=?", (request_id,)).fetchone()
        if row is None:
            return 0
        cur = self.conn.execute("UPDATE song_requests SET status=?, memo=? WHERE song_key=?",
                                (status, memo, row["song_key"]))
        self.conn.commit()
        return cur.rowcount

    # ---------- API 사용량 ----------
    def add_usage(self, purpose, model, inp, out, cache_read, cache_write, searches, cost) -> None:
        self.conn.execute("INSERT INTO api_usage(ts, purpose, model, input, output, cache_read, cache_write, searches, cost) "
                          "VALUES (?,?,?,?,?,?,?,?,?)",
                          (now(), purpose, model or "", inp, out, cache_read, cache_write, searches, cost))
        self.conn.commit()

    def usage_summary(self, since: str = "", until: str = "9999") -> dict:
        """기간 동안의 합계 + 용도별 합계."""
        cols = ("COUNT(*) AS calls, COALESCE(SUM(input),0) AS input, COALESCE(SUM(output),0) AS output, "
                "COALESCE(SUM(cache_read),0) AS cache_read, COALESCE(SUM(cache_write),0) AS cache_write, "
                "COALESCE(SUM(searches),0) AS searches, COALESCE(SUM(cost),0) AS cost")
        total = dict(self.conn.execute(f"SELECT {cols} FROM api_usage WHERE ts>=? AND ts<?", (since, until)).fetchone())
        total["by_purpose"] = [dict(r) for r in self.conn.execute(
            f"SELECT purpose, {cols} FROM api_usage WHERE ts>=? AND ts<? GROUP BY purpose ORDER BY cost DESC",
            (since, until))]
        return total

    def usage_by_day(self, days: int = 30) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT substr(ts,1,10) AS day, COUNT(*) AS calls, SUM(cost) AS cost, "
            "SUM(cache_read) AS cache_read, SUM(input + cache_write) AS fresh FROM api_usage "
            "GROUP BY day ORDER BY day DESC LIMIT ?", (days,)).fetchall()

    def stats(self) -> dict:
        q = lambda s: self.conn.execute(s).fetchone()[0]
        return {
            "시청자 수": q("SELECT COUNT(*) FROM viewers"),
            "답변한 채팅": q("SELECT COUNT(*) FROM chat_log"),
            "좋다고 평가": q("SELECT COUNT(*) FROM chat_log WHERE rating='good'"),
            "고쳐준 답변": q("SELECT COUNT(*) FROM chat_log WHERE rating='bad'"),
            "아직 안 본 답변": q("SELECT COUNT(*) FROM chat_log WHERE rating IS NULL"),
            "시청자에게 배운 것 (승인 대기)": q("SELECT COUNT(*) FROM learn_candidates WHERE status='pending'"),
            "콘텐츠 요청 (대기)": q("SELECT COUNT(*) FROM content_requests WHERE status='waiting'"),
            "노래 신청 (대기 중인 곡)": q("SELECT COUNT(DISTINCT song_key) FROM song_requests WHERE status='waiting'"),
        }
