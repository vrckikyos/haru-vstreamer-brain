"""방송이 끝나면 만드는 리포트: 오늘 배운 것 / 무시한 것 + 알림.

1. 시청자에게 배운 '배울 것 후보'를 웹 검색으로 사실 확인한다.
   - 사실이면 하루의 지식(04_knowledge.yaml)에 바로 넣는다 → 리포트에서 내가 지울 수 있다.
   - 틀리면 배우지 않는다. 확인이 안 되면 learn 명령에서 내가 직접 정한다.
2. 오늘 새로 기억한 시청자 이야기, 읽지 않고 넘긴 채팅, 디스전 신청을 모은다.
3. reports/ 폴더에 리포트를 쓰고, 윈도우 알림을 띄운 뒤 리포트 파일을 연다.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from .factcheck import verify
from .llm import LLMError


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def check_candidates(brain, keyword_fn: Callable[[str], list[str]], log=print) -> dict:
    """아직 확인 안 한 배울 것 후보를 사실 확인하고 처리한다."""
    out = {"learned": [], "wrong": [], "unsure": [], "error": ""}
    rows = brain.db.pending_candidates(200, unchecked_only=True)
    for row in rows:
        log(f"   🔎 확인 중: {row['content']}")
        try:
            r = verify(brain.llm, row["content"], row["chat"])
        except LLMError as e:
            out["error"] = str(e)
            break
        src = ", ".join(r["sources"])
        note = f"{r['verdict']}: {r['summary']}" + (f" (출처: {src})" if src else "")
        item = {"viewer": row["viewer"], "chat": row["chat"], "content": row["content"],
                "summary": r["summary"], "sources": r["sources"]}
        if r["verdict"] == "사실":
            kid = brain.persona.add("knowledge", {
                "title": r["summary"][:24], "keywords": keyword_fn(row["content"] + " " + r["summary"]),
                "content": f"{r['summary']} (시청자 {row['viewer']}에게 배우고 검색으로 확인함)",
                "source": src})
            brain.db.set_candidate(row["id"], "approved", f"{note} → {kid}")
            out["learned"].append({**item, "kid": kid})
        elif r["verdict"] == "틀림":
            brain.db.set_candidate(row["id"], "wrong", note)
            out["wrong"].append(item)
        else:
            brain.db.set_candidate(row["id"], "pending", note)  # learn 명령에서 직접 정하기
            out["unsure"].append(item)
    return out


def money(brain, usd: float) -> str:
    """$0.123 (약 172원)"""
    rate = (brain.cfg.get("llm") or {}).get("usd_to_krw", 1400)
    return f"${usd:.3f} (약 {usd * rate:,.0f}원)"


def usage_lines(brain, since: str = "", until: str = "9999") -> list[str]:
    """기간 동안의 API 사용량을 사람이 읽기 쉬운 줄로."""
    u = brain.db.usage_summary(since, until)
    if not u["calls"]:
        return ["- API를 쓰지 않았어요 (dryrun이거나 대답한 채팅이 없음)"]
    total_in = u["input"] + u["cache_read"] + u["cache_write"]
    hit = u["cache_read"] / total_in * 100 if total_in else 0
    talk = next((p for p in u["by_purpose"] if p["purpose"] == "대화"), None)
    L = [f"- 합계: **{money(brain, u['cost'])}** · AI 호출 {u['calls']}번"]
    if talk and talk["calls"]:
        L.append(f"- 하루의 대답 한 번에 평균 {money(brain, talk['cost'] / talk['calls'])}")
    L.append(f"- 캐시로 아낀 비율: 입력의 {hit:.0f}%를 싸게 읽음")
    L += [f"  - {p['purpose']}: {money(brain, p['cost'])} ({p['calls']}번)" for p in u["by_purpose"]]
    return L


def make_report(brain, keyword_fn: Callable[[str], list[str]], root: Path, log=print) -> tuple[Path, dict]:
    since = brain.db.get_meta("last_report_ts") or (datetime.now() - timedelta(hours=24)).isoformat(timespec="seconds")
    name = brain.persona.identity.get("name", "스트리머")

    checked = check_candidates(brain, keyword_fn, log)

    viewer_notes, ignored, not_learned = [], [], []
    for row in brain.db.logs_since(since):
        flags = json.loads(row["flags"] or "[]")
        for f in flags:
            if f.startswith("시청자 기억:"):
                viewer_notes.append({"viewer": row["viewer"], "note": f[len("시청자 기억:"):]})
        skip = next((f for f in flags if f.startswith("읽지 않고 넘김:")), None)
        if skip:
            ignored.append({"viewer": row["viewer"], "chat": row["chat"], "why": skip.split(":", 1)[1]})
        elif "학습 제외" in flags:
            not_learned.append({"viewer": row["viewer"], "chat": row["chat"]})
    disses = [d for d in brain.db.diss_list("pending") if d["ts"] >= since]
    ideas = brain.db.content_since(since)

    # 지울 수 있는 것들 (report 명령에서 번호로 지움)
    deletable = [{"kind": "knowledge", "id": x["kid"], "label": x["summary"]} for x in checked["learned"]]
    deletable += [{"kind": "viewer_note", "viewer": v["viewer"], "note": v["note"],
                   "label": f"{v['viewer']}: {v['note']}"} for v in viewer_notes]
    for i, d in enumerate(deletable, 1):
        d["no"] = i

    L = [f"# {name} 방송 리포트 — {datetime.now():%Y-%m-%d %H:%M}", ""]
    L += ["## 🎓 오늘 배운 것 (검색으로 사실 확인 후 지식에 넣음)", ""]
    for d in [d for d in deletable if d["kind"] == "knowledge"]:
        x = next(c for c in checked["learned"] if c["kid"] == d["id"])
        L.append(f"- **[{d['no']}]** {x['summary']}  \n  ↳ {x['viewer']}: \"{x['chat']}\" · 출처: {', '.join(x['sources']) or '-'}")
    if not checked["learned"]:
        L.append("- 없음")
    L += ["", "## 💬 새로 기억한 시청자 이야기", ""]
    for d in [d for d in deletable if d["kind"] == "viewer_note"]:
        L.append(f"- **[{d['no']}]** {d['label']}")
    if not viewer_notes:
        L.append("- 없음")
    L += ["", "## ❓ 확인이 안 돼서 보류한 것 → `python main.py learn`에서 직접 정하기", ""]
    L += [f"- {x['content']} ({x['viewer']}) — {x['summary']}" for x in checked["unsure"]] or ["- 없음"]
    if checked["error"]:
        L.append(f"- ⚠ 사실 확인을 못 했어요: {checked['error']} → 남은 후보는 learn에서 직접 정하기")
    L += ["", "## ❌ 틀린 정보라 배우지 않은 것", ""]
    L += [f"- {x['content']} ({x['viewer']}) → 실제로는: {x['summary']}" for x in checked["wrong"]] or ["- 없음"]
    L += ["", "## 🙈 무시한 것 (읽지 않고 넘긴 채팅)", ""]
    L += [f"- {x['viewer']}: \"{x['chat']}\" ({x['why']})" for x in ignored] or ["- 없음"]
    L += ["", "## 🚫 배우지 않은 채팅 (조심할 주제가 걸림)", ""]
    L += [f"- {x['viewer']}: \"{x['chat']}\"" for x in not_learned] or ["- 없음"]
    L += ["", "## 🎤 확인을 기다리는 디스전 신청 → `python main.py diss`", ""]
    L += [f"- #{d['id']} {d['viewer']}: \"{d['chat']}\"" for d in disses] or ["- 없음"]
    L += ["", "## 💡 시청자가 해달라고 한 콘텐츠 → `python main.py ideas`", ""]
    L += [f"- #{c['id']} {c['content']} ({c['viewer']})" for c in ideas] or ["- 없음"]
    L += ["", "## 💸 이번 방송 API 비용 (대략) → 자세히: `python main.py cost`", ""]
    L += usage_lines(brain, since)
    L += ["", "---", "", "지울 것이 있으면: `python main.py report` 를 실행하고 위의 **[번호]**를 입력하세요."]

    folder = root / "reports"
    folder.mkdir(exist_ok=True)
    path = folder / f"{datetime.now():%Y-%m-%d_%H%M}.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")

    brain.db.set_meta("last_report", json.dumps({"path": str(path), "items": deletable}, ensure_ascii=False))
    brain.db.set_meta("last_report_ts", _now())
    summary = {"learned": len(checked["learned"]), "viewer_notes": len(viewer_notes), "unsure": len(checked["unsure"]),
               "wrong": len(checked["wrong"]), "ignored": len(ignored), "disses": len(disses),
               "ideas": len(ideas)}
    return path, summary


TOAST_PS = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$x = $t.GetElementsByTagName('text')
$x.Item(0).AppendChild($t.CreateTextNode($env:TOAST_TITLE)) > $null
$x.Item(1).AppendChild($t.CreateTextNode($env:TOAST_BODY)) > $null
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($t))
"""


def notify(title: str, body: str, open_path: Path | None = None) -> None:
    """윈도우 알림을 띄우고 리포트 파일을 연다. 윈도우가 아니면 조용히 넘어간다."""
    if sys.platform != "win32":
        return
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", TOAST_PS], timeout=15, check=False,
                       env={**os.environ, "TOAST_TITLE": title, "TOAST_BODY": body},
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
    if open_path:
        try:
            os.startfile(str(open_path))  # 기본 프로그램(메모장 등)으로 열기
        except OSError:
            pass
