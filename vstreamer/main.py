"""AI 버추얼 스트리머 — 성격 저장공간 + 두뇌 실행기

사용법:
  python main.py chat               채팅으로 대화해 보기 (방송 연습)
  python main.py inspect "채팅"     이 채팅에 무엇을 떠올리는지 확인 (AI 호출 없음)
  python main.py teach rules        새 원칙 가르치기 (rules/topics/knowledge/memories/examples/viewer)
  python main.py review             방송 답변 돌아보며 칭찬하거나 고쳐주기 (육아)
  python main.py stats              지금까지 쌓인 것 보기
  python main.py learn              시청자에게 배운 것 승인하기 (승인한 것만 하루의 지식이 됨)
  python main.py songs              노래 신청 목록 보기 (songs all / songs done 번호 / songs skip 번호)
  python main.py releases fetch     최근 힙합 음반 모으기 (releases add / releases list 검색어)
  python main.py listen 유튜브주소   유튜브나 음원/뮤비 파일을 듣고 하루의 감상 남기기
  python main.py end                방종인사 후 10초 뒤 OBS 방송 끄기 + 방송 리포트와 알림
  python main.py report             마지막 리포트에서 지울 것 지우기 (report --make: 지금 리포트 만들기)
  python main.py diss               디스전 신청 확인하고 준비하기 (diss list / diss run 번호)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from engine import Brain  # noqa: E402

KEY_ENVS = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OBS_WS_PASSWORD")


def load_user_env() -> None:
    """setx로 넣은 키는 새 터미널에서만 보인다. 지금 터미널에 없으면 윈도우 사용자 환경변수에서 바로 읽어온다."""
    if sys.platform != "win32":
        return
    import os
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            for n in KEY_ENVS:
                if not os.environ.get(n):
                    try:
                        os.environ[n] = winreg.QueryValueEx(k, n)[0]
                    except OSError:
                        pass
    except OSError:
        pass
from engine.prompt import build_system, josa  # noqa: E402

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8")
    except Exception:
        pass


def ask(label: str, required: bool = False, default: str = "") -> str:
    while True:
        hint = f" [{default}]" if default else ""
        v = input(f"  {label}{hint}: ").strip().lstrip("﻿") or default
        if v or not required:
            return v
        print("  ↳ 꼭 적어주세요.")


def ask_list(label: str) -> list[str]:
    v = ask(label + " (쉼표로 구분)")
    return [x.strip() for x in v.split(",") if x.strip()]


STOPWORDS = {"해봐", "해줘", "했어", "하는", "진짜", "너무", "오늘", "그냥", "근데", "그럼", "하루", "한번", "한번만", "좀", "막",
             "있어", "없어", "뭐야", "어때", "같아", "좋아", "싶어"}


def guess_keywords(text: str) -> list[str]:
    """채팅에서 '비슷한 상황을 알아챌 단어'를 대충 뽑는다. (teach/review에서 직접 고칠 수 있음)"""
    tokens = re.findall(r"[가-힣A-Za-z0-9]+", text)
    out: list[str] = []
    for w in tokens:
        if len(w) > 2:
            w = re.sub(r"(은|는|이|가|을|를|에|의|도|야|아|요|이야|했어|해줘|해봐)$", "", w)
        if w in STOPWORDS or w in out:
            continue
        if len(w) >= 2 or (len(w) == 1 and "가" <= w <= "힣" and len(tokens) <= 4):
            out.append(w)
    return out[:5]


def show_recall(recall) -> None:
    groups = [("절대 원칙(항상)", recall.core_rules, "rule"), ("관련 원칙", recall.rules, "rule"),
              ("걸린 주제", recall.topics, "topic"), ("지식", recall.knowledge, "title"),
              ("기억", recall.memories, "title"), ("참고 예시", recall.examples, "chat"),
              ("교훈", recall.lessons, "correction")]
    for label, items, f in groups:
        if items:
            print(f"   · {label}: " + ", ".join(f"{e.get('id')}({str(e.get(f, ''))[:18]})" for e in items))


# ------------------------------------------------------------------ chat
def cmd_chat(brain: Brain, args) -> None:
    name = brain.persona.identity.get("name", "스트리머")
    print(f"\n🎙  {name} 방송 연습 모드 (AI: {brain.llm.provider})")
    if brain.test:
        print("   🧪 테스트 모드: 하루가 아무것도 배우거나 기억하지 않아요. 끝나면 오늘 대화는 전부 사라져요.")
    if brain.free:
        print(f"   🆓 무료 연습용 연결 ({brain.llm.model}). 실제 방송의 Claude와 말투가 조금 다를 수 있고, "
              "랩 비교 검색은 건너뛰어요.")
    if brain.llm.missing_key:
        print(f"   ⚠ {brain.llm.missing_key}")
    if brain.llm.provider == "dryrun":
        print("   ⚠ 지금은 dryrun이라 하루가 진짜로 대답하지 않아요. config.yaml의 provider를 anthropic으로 바꾸고 API 키를 넣으세요.")
    print("   '닉네임: 채팅' 형식으로 입력하세요. 닉네임을 생략하면 직전 닉네임으로 보내요.")
    print("   /떠올림 : 무엇을 떠올렸는지 보기 켜기/끄기   /끝 : 종료")
    print("   /초기화 : 화면과 대화를 지우고 성격 파일·설정을 다시 읽어서 새로 시작"
          + ("" if brain.test else " (일반 모드라 이미 저장된 기억은 남아요)"))
    print("   /구독 닉네임 : 구독 반응   /후원 닉네임 1000 메시지 : 후원 반응")
    from engine.avatar import Avatar
    avatar = Avatar(brain.cfg.get("avatar"))
    if avatar.enabled:
        print("   🎭 아바타 화면: " + ("연결됨 — 대답할 때 표정과 입이 움직여요" if avatar.send("neutral")
                                else "꺼져 있음 (auto_rig 폴더에서 python auto_rig.py 를 켜면 연결돼요)"))
    print()
    viewer, show = "테스트시청자", args.show
    from engine.memory_db import now
    started = now()
    while True:
        try:
            line = input("💬 ").strip().lstrip("﻿")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line in ("/끝", "/quit", "/q"):
            break
        if line in ("/초기화", "/다시", "/reset"):
            try:
                fresh = Brain(ROOT, test=brain.test, free=brain.free)
            except Exception as e:  # 성격 파일을 고치다 실수했으면 알려주고 지금 대화는 그대로 이어간다
                print(f"   ⚠ 다시 읽을 수 없어요 (지금 대화는 그대로예요): {e}\n")
                continue
            brain.db.conn.close()  # 테스트 모드면 이때 오늘 대화가 전부 사라진다
            import os
            os.system("cls" if os.name == "nt" else "clear")
            return cmd_chat(fresh, args)
        if line in ("/떠올림", "/show"):
            show = not show
            print(f"   (떠올림 보기 {'켜짐' if show else '꺼짐'})")
            continue
        # 금액은 5200 / 5,200 / 5,200치즈 / 5200원 모두 받고, 앞에 '메시지:'를 붙여도 된다
        ev = re.match(r"^/(구독|후원)\s+(\S+)(?:\s+(\d[\d,]*)\s*(?:치즈|원)?)?\s*(?:(?:메시지|메세지)\s*[:：]\s*)?(.*)$", line)
        if ev:  # 치지직 연결 전에 구독·후원 반응 연습: /구독 닉네임, /후원 닉네임 1000 메시지
            if ev.group(1) == "구독":
                r = brain.on_subscribe(ev.group(2))
            else:
                r = brain.on_donation(ev.group(2), int((ev.group(3) or "1000").replace(",", "")), ev.group(4))
            print(f"🌟 {name}: {r.text}\n")
            avatar.react(r.text)
            continue
        m = re.match(r"^([^:：]{1,20})[:：]\s*(.+)$", line)
        if m:
            viewer, line = m.group(1).strip(), m.group(2).strip()
        r = brain.respond(viewer, line)
        for f in r.flags:
            if f.startswith("AI오류") and not show:
                print(f"   ⚠ {f}")
        if show:
            show_recall(r.recall)
            for f in r.flags:
                print(f"   ⚑ {f}")
        if r.display:
            print("   ┌ 방송 화면 ─────────")
            for ln in r.display.splitlines():
                print(f"   │ {ln}")
            print("   └───────────────────")
        print(f"🌟 {name}: {r.text or '(이 채팅은 넘어감)'}\n")
        avatar.react(r.text)
    u = brain.db.usage_summary(started)
    if u["calls"]:
        from engine.report import money
        print(f"💸 이번 대화에 쓴 API 비용: {money(brain, u['cost'])} (호출 {u['calls']}번, 대략)")
    print("테스트 끝. 저장된 건 없어요." if brain.test else "방송 종료. 'python main.py review'로 오늘 답변을 돌아볼 수 있어요.")


# ------------------------------------------------------------------ inspect
def cmd_inspect(brain: Brain, args) -> None:
    viewer = {"name": args.viewer, "status": "chatting", "visits": 1, "notes": ""}
    recall = brain.retriever.recall(args.chat)
    print(f"\n채팅: {args.chat}\n떠올린 것:")
    show_recall(recall)
    for r in brain.music.find_in_chat(args.chat):
        print(f"   · 음반: {r['artist']} - {r['title']} ({'감상 있음' if r['impressions'] else '아직 안 들음'})")
    if args.full:
        print("\n" + "=" * 60 + "\nAI에게 넘어가는 지시문 전체:\n" + "=" * 60)
        print(build_system(brain.persona, recall, viewer, [], []))


# ------------------------------------------------------------------ teach
def cmd_teach(brain: Brain, args) -> None:
    p, sec = brain.persona, args.section
    print(f"\n📚 가르치기: {sec}  (빈칸으로 두면 건너뜀)\n")
    if sec == "rules":
        kind = ask("해야 할 것이면 do, 하면 안 되는 것이면 dont", True, "dont")
        entry = {"kind": kind,
                 "priority": int(ask("중요도 (3=절대, 2=중요, 1=권장)", True, "2")),
                 "rule": ask("원칙", True),
                 "why": ask("이유 (이걸 적어야 처음 보는 상황에도 응용해요)", True),
                 "keywords": ask_list("떠올릴 단어들")}
    elif sec == "topics":
        entry = {"topic": ask("주제 이름", True),
                 "level": ask("allowed / caution / forbidden", True, "caution"),
                 "keywords": ask_list("이 주제를 알아챌 단어들"),
                 "guidance": ask("이 주제가 나오면 어떻게 생각하고 대처할지 (멘트 말고 원칙)", True)}
    elif sec == "knowledge":
        entry = {"title": ask("제목", True), "keywords": ask_list("떠올릴 단어들"),
                 "content": ask("내용", True)}
    elif sec == "memories":
        entry = {"title": ask("무슨 일", True), "keywords": ask_list("떠올릴 단어들"),
                 "content": ask("자세히", True), "feeling": ask("그때 느낀 감정")}
    elif sec == "examples":
        chat = ask("이런 채팅이 오면", True)
        entry = {"keywords": ask_list("떠올릴 단어들") or guess_keywords(chat), "chat": chat,
                 "good_reply": ask("좋은 답의 느낌", True), "bad_reply": ask("나쁜 답의 느낌"),
                 "why": ask("왜 그게 좋은지", True)}
    elif sec == "viewer":
        who = ask("시청자 닉네임", True)
        brain.db.add_viewer_note(who, ask("기억할 것", True))
        print(f"\n✅ {who} 님에 대해 기억했어요.")
        return
    else:
        print("rules / topics / knowledge / memories / examples / viewer 중에서 골라주세요.")
        return
    new_id = p.add(sec, {k: v for k, v in entry.items() if v not in ("", [])})
    print(f"\n✅ {new_id} 로 저장했어요. 다음 채팅부터 바로 반영돼요.")


# ------------------------------------------------------------------ review (육아)
def cmd_review(brain: Brain, args) -> None:
    rows = brain.db.unrated(args.limit)
    name = brain.persona.identity.get("name", "스트리머")
    if not rows:
        print("돌아볼 답변이 없어요. 먼저 chat으로 방송해 보세요.")
        return
    print(f"\n🧸 {name}의 답변 돌아보기 — g: 잘했어  b: 고쳐줄래  s: 넘기기  q: 그만\n")
    for row in rows:
        print("-" * 60)
        print(f"[{row['ts']}] {row['viewer']}: {row['chat']}")
        print(f"   → {name}: {row['reply'] or '(답하지 않음)'}")
        k = ask("평가 (g/b/s/q)", True, "s").lower()
        if k == "q":
            break
        if k == "g":
            brain.db.rate(row["id"], "good")
            if ask("좋은 예시로 남길까요? (y/n)", default="n").lower() == "y":
                brain.persona.add("examples", {"keywords": guess_keywords(row["chat"]), "chat": row["chat"],
                                               "good_reply": row["reply"], "why": ask("뭐가 좋았나요", True)})
            continue
        if k != "b":
            continue
        wrong = ask("뭐가 잘못됐나요", True)
        correction = ask("앞으로 어떻게 생각하고 행동해야 하나요 (원칙으로)", True)
        better = ask("이랬으면 좋았을 답의 느낌 (선택)")
        kws = ask_list(f"비슷한 상황을 알아챌 단어들 (비우면 자동: {', '.join(guess_keywords(row['chat']))})") \
            or guess_keywords(row["chat"])
        lid = brain.persona.add("lessons", {"situation": f"{row['viewer']}의 채팅에 답할 때", "chat": row["chat"],
                                            "bad_reply": row["reply"], "what_went_wrong": wrong,
                                            "correction": correction, "keywords": kws})
        made = [lid]
        if better:
            made.append(brain.persona.add("examples", {"keywords": kws, "chat": row["chat"], "good_reply": better,
                                                       "bad_reply": row["reply"], "why": correction}))
        if ask("이걸 앞으로 늘 지킬 원칙으로도 만들까요? (y/n)", default="n").lower() == "y":
            made.append(brain.persona.add("rules", {
                "kind": "do", "priority": int(ask("중요도 (3=절대, 2=중요)", True, "2")),
                "rule": correction, "why": wrong, "keywords": kws}))
        brain.db.rate(row["id"], "bad", correction)
        print(f"   ✅ 배웠어요: {', '.join(made)}")
    print("\n돌아보기 끝. 배운 내용은 다음 채팅부터 바로 반영돼요.")


# ------------------------------------------------------------------ songs (노래 신청 목록)
SONG_STATUS = {"waiting": "대기", "done": "커버 완료", "skip": "안 하기로"}


def cmd_songs(brain: Brain, args) -> None:
    if args.action in ("done", "skip", "wait"):
        if args.id is None:
            sys.exit(f"번호를 같이 적어주세요. 예: python main.py songs {args.action} 3")
        status = {"wait": "waiting"}.get(args.action, args.action)
        n = brain.db.set_song_status(args.id, status, " ".join(args.memo))
        print(f"✅ {args.id}번 곡을 '{SONG_STATUS[status]}'(으)로 바꿨어요. (신청 {n}건)" if n
              else f"{args.id}번 신청을 찾을 수 없어요.")
        return
    status = None if args.action == "all" else "waiting"
    rows = brain.db.song_list(status)
    title = "전체 노래 신청" if status is None else "대기 중인 노래 신청"
    print(f"\n🎤 {title} (많이 신청된 순)\n")
    if not rows:
        print("   아직 없어요. 채팅에서 '!하루야노래해 [가수] - [곡제목]'으로 신청받을 수 있어요.")
        return
    for r in rows:
        tag = "" if status else f" [{SONG_STATUS.get(r['status'], r['status'])}]"
        print(f"   {r['id']:>4}번  {r['artist']} - {r['title']}  ×{r['cnt']}{tag}")
        print(f"          신청: {r['viewers']}  (처음 {r['first_ts'][:10]})")
    print("\n   커버를 올렸으면:  python main.py songs done 번호")
    print("   안 하기로 했으면: python main.py songs skip 번호")


IDEA_STATUS = {"waiting": "대기", "done": "했음", "skip": "안 하기로"}


def cmd_ideas(brain: Brain, args) -> None:
    """시청자가 '이거 해줘' 한 콘텐츠 요청 저장소."""
    if args.action in ("done", "skip", "wait"):
        if args.id is None:
            sys.exit(f"번호를 같이 적어주세요. 예: python main.py ideas {args.action} 3")
        status = {"wait": "waiting"}.get(args.action, args.action)
        ok = brain.db.set_content_status(args.id, status, " ".join(args.memo))
        print(f"✅ {args.id}번을 '{IDEA_STATUS[status]}'(으)로 바꿨어요." if ok else f"{args.id}번 요청을 찾을 수 없어요.")
        return
    status = None if args.action == "all" else "waiting"
    rows = brain.db.content_list(status)
    print(f"\n💡 {'전체' if status is None else '대기 중인'} 콘텐츠 요청\n")
    if not rows:
        print("   아직 없어요. 채팅에서 '!하루야해줘 하고 싶은 것'으로 받거나, 대화 중 '이거 해줘'를 하루가 알아서 적어둬요.")
        return
    for r in rows:
        tag = "" if status else f" [{IDEA_STATUS.get(r['status'], r['status'])}]"
        memo = f"  · 메모: {r['memo']}" if r["memo"] else ""
        print(f"   {r['id']:>4}번  {r['content']}{tag}  — {r['viewer']} ({r['ts'][:10]}){memo}")
        print(f"          채팅: \"{r['chat']}\"")
    print("\n   방송으로 했으면:  python main.py ideas done 번호 [메모]")
    print("   안 하기로 했으면: python main.py ideas skip 번호")


# ------------------------------------------------------------------ raps (하루가 쓴 가사)
def cmd_raps(brain: Brain, args) -> None:
    """시청자 부탁으로 하루가 직접 쓴 랩 가사 보기. 마음에 드는 건 keep으로 표시해두면 커버·유튜브용으로 모아볼 수 있다."""
    if args.action in ("show", "keep", "unkeep"):
        if args.id is None:
            sys.exit(f"번호를 같이 적어주세요. 예: python main.py raps {args.action} 3")
        if args.action != "show":
            ok = brain.db.keep_rap(args.id, args.action == "keep")
            print(f"✅ {args.id}번을 {'보관함에 넣었어요' if args.action == 'keep' else '보관함에서 뺐어요'}."
                  if ok else f"{args.id}번 가사를 찾을 수 없어요.")
            return
        r = brain.db.get_rap(args.id)
        if not r:
            sys.exit(f"{args.id}번 가사를 찾을 수 없어요.")
        print(f"\n🎤 {r['id']}번 · {r['kind']} {r['bars']}마디{' ⭐' if r['keep'] else ''}  — {r['viewer']}의 부탁 ({r['ts'][:16]})")
        print(f"   부탁: \"{r['chat']}\"\n")
        for ln in r["lyrics"].splitlines():
            print(f"   {ln}")
        print()
        return
    rows = brain.db.raps(keep_only=args.action == "kept")
    print(f"\n🎤 하루가 쓴 가사 {'(보관함)' if args.action == 'kept' else '(최근 30개)'}\n")
    if not rows:
        print("   아직 없어요. 채팅에서 '16마디 써봐', '훅 써줘'처럼 부탁하면 하루가 써요.")
        return
    for r in rows:
        first = r["lyrics"].splitlines()[0] if r["lyrics"] else ""
        print(f"   {r['id']:>4}번 {'⭐' if r['keep'] else '  '} {r['kind']} {r['bars']}마디 — {r['viewer']} ({r['ts'][:10]})  \"{first[:30]}…\"")
    print("\n   전체 보기: python main.py raps show 번호   보관: raps keep 번호   보관함: raps kept")


# ------------------------------------------------------------------ learn (시청자에게 배운 것 승인)
def cmd_learn(brain: Brain, args) -> None:
    rows = brain.db.pending_candidates(args.limit)
    name = brain.persona.identity.get("name", "스트리머")
    if not rows:
        print("승인을 기다리는 배울 것이 없어요.")
        return
    print(f"\n🎓 시청자 선생님들이 {name}에게 가르쳐 준 것 — a: 배우기  e: 고쳐서 배우기  r: 버리기  s: 넘기기  q: 그만\n")
    for row in rows:
        print("-" * 60)
        print(f"[{row['ts']}] {row['viewer']}: {row['chat']}")
        print(f"   → 배울 것: {row['content']}")
        if row['note']:
            print(f"   🔎 확인 결과: {row['note']}")
        k = ask("선택 (a/e/r/s/q)", True, "s").lower()
        if k == "q":
            break
        if k == "r":
            brain.db.set_candidate(row["id"], "rejected")
            continue
        if k not in ("a", "e"):
            continue
        content = ask("고쳐 쓰기", True, row["content"]) if k == "e" else row["content"]
        kws = ask_list(f"떠올릴 단어들 (비우면 자동: {', '.join(guess_keywords(content))})") or guess_keywords(content)
        kid = brain.persona.add("knowledge", {"title": content[:24], "keywords": kws,
                                              "content": f"{content} (시청자 {row['viewer']}에게 배움)"})
        brain.db.set_candidate(row["id"], "approved")
        print(f"   ✅ {kid}로 배웠어요.")
    print("\n끝. 배운 내용은 다음 채팅부터 바로 반영돼요.")


# ------------------------------------------------------------------ releases (힙합 발매 정보)
def show_release(i: int | str, r) -> None:
    heard = "🎧 들어봄" if r["heard"] else "아직 안 들음"
    print(f"   [{i}] {r['artist']} - {r['title']}  ({r['release_date'] or '날짜 모름'}, {r['kind'] or '-'})  {heard}")


def cmd_releases(brain: Brain, args) -> None:
    store = brain.music
    if args.action == "fetch":
        print(f"\n📡 최근 {args.days}일 동안 나온 힙합 음반을 MusicBrainz에서 모으는 중...")
        new, seen = store.fetch_musicbrainz(days=args.days)
        print(f"\n✅ {seen}개를 살펴보고 {new}개를 새로 저장했어요.")
        print("   국내 앨범이 빠졌으면: python main.py releases add")
    elif args.action == "add":
        print("\n💿 음반 직접 추가 (국내 힙합처럼 자동 수집에서 빠진 것)\n")
        rid = store.add_manual(ask("가수", True), ask("음반 제목", True),
                               ask("발매일 (예: 2026-12-05)"), ask("종류 (Album / EP / Single)", default="Album"))
        print(f"\n✅ 저장했어요 ({rid}). 들어보고 감상을 남기려면: python main.py listen 유튜브주소")
    else:
        rows = store.search(args.query or "", args.limit)
        print(f"\n💿 저장된 힙합 음반{f' (검색: {args.query})' if args.query else ''} — 최근 발매 순\n")
        if not rows:
            print("   없어요. 'python main.py releases fetch'로 모으거나 'releases add'로 추가하세요.")
        for r in rows:
            show_release(r["id"], r)


# ------------------------------------------------------------------ listen (감상 도우미)
def ask_multiline(label: str) -> str:
    print(f"  {label}")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip() == "끝":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def pick_release(brain: Brain):
    store = brain.music
    q = ask("어떤 음반인가요? 가수나 제목으로 검색 (목록에 없으면 비워두고 새로 추가)")
    rows = store.search(q, 10) if q else []
    for i, r in enumerate(rows, 1):
        show_release(i, r)
    if rows:
        k = ask("번호를 고르세요 (새로 추가하려면 n)", True, "1")
        if k.isdigit() and 1 <= int(k) <= len(rows):
            return store.get(rows[int(k) - 1]["id"])
    print("  새 음반으로 추가할게요.")
    rid = store.add_manual(ask("가수", True, q), ask("음반 제목", True),
                           ask("발매일 (예: 2026-12-05)"), ask("종류 (Album / EP / Single)", default="Single"))
    return store.get(rid)


IMPRESSION_TASK = """너는 버추얼 스트리머 '{name}'이다. {one_line}
성격:
{personality}
말투: {tone}
좋아하는 것: {likes}

방금 이 음악을 직접 듣고 봤다. [청취 노트]는 네 귀와 눈이 받아들인 것이고, [운영자 메모]는 같이 들은 친구의 이야기다.
이걸 바탕으로 '{name}'로서 진짜로 느낀 감상을 네 말로 남겨라. 이 감상은 나중에 방송에서 시청자와 이 곡 이야기를 할 때 떠올리는 기억이 된다.

반드시 아래 형식으로만 써라.
[감상]
3~5문장. "나는 ~하게 느꼈어"처럼 1인칭으로, {name}의 말투로. 소리나 장면을 구체적으로 짚어라. 좋아하는 아티스트나 앨범과 비교해도 좋다.
[가사 해석]
가사나 가사 주제를 보고 네가 해석한 것 2~4문장. 가사 원문은 옮겨 적지 않는다(짧은 표현 몇 단어 인용까지만). 가사 정보가 전혀 없으면 '없음'이라고만 쓴다.

들리지 않은 것을 지어내지 마라."""


def write_impression(brain: Brain, rel, track: str, notes: str, memo: str, lyrics: str) -> tuple[str, str]:
    me = brain.persona.identity
    name = me.get("name", "스트리머")
    system = IMPRESSION_TASK.format(
        name=name, one_line=me.get("one_line", ""),
        personality="\n".join(f"- {p}" for p in me.get("personality") or []),
        tone=(me.get("speech_style") or {}).get("tone", ""), likes=", ".join(map(str, me.get("likes") or [])))
    what = f"{rel['artist']} - {rel['title']}" + (f" 중 '{track}'" if track else " (앨범 전체)")
    parts = [f"[음악] {what} ({rel['release_date'] or '발매일 모름'})"]
    if notes:
        parts.append(f"[청취 노트]\n{notes}")
    if memo:
        parts.append(f"[운영자 메모]\n{memo}")
    if lyrics:
        parts.append(f"[가사 — 해석용으로만 보고, 옮겨 적지 말 것]\n{lyrics}")
    old = brain.llm.max_tokens
    brain.llm.max_tokens = max(old, 4000)
    try:
        out = brain.llm.generate(system, [{"role": "user", "content": "\n\n".join(parts)}], purpose="감상")
    finally:
        brain.llm.max_tokens = old
    m = re.search(r"\[감상\]\s*(.*?)\s*(?:\[가사 해석\]\s*(.*))?$", out, re.S)
    impression = (m.group(1) if m else out).strip()
    lyrics_note = (m.group(2) or "").strip() if m else ""
    return impression, "" if lyrics_note in ("없음", "없음.") else lyrics_note


def cmd_listen(brain: Brain, args) -> None:
    from engine.ears import Ears, EarsError, is_youtube

    name = brain.persona.identity.get("name", "스트리머")
    print(f"\n🎧 {name}의 감상 도우미 (빈칸으로 두면 건너뜀)\n")
    rel = pick_release(brain)
    track = ask("곡 제목 (앨범 전체에 대한 감상이면 비우기)")

    notes = ""
    if args.source:
        kind = "유튜브" if is_youtube(args.source) else "파일"
        print(f"\n  {josa(name, '이/가')} {kind}을(를) 듣고 보는 중... (곡 길이에 따라 1~2분 걸려요)")
        try:
            notes = Ears(brain.cfg.get("ears") or {}).listen(
                args.source, hint=f"{rel['artist']} - {track or rel['title']}")
            print("\n── 청취 노트 ──────────────────────\n" + notes + "\n───────────────────────────────────")
        except EarsError as e:
            print(f"\n  ⚠ {e}")
            if ask("귀 없이 메모와 가사만으로 계속할까요? (y/n)", default="n").lower() != "y":
                return
    memo = ask("\n내가 들어본 느낌 메모 (선택, 예: 비트 묵직함, 훅 중독적)")
    lyrics = ask_multiline("가사를 해석하게 하려면 정식 서비스에서 복사해 붙여넣고, 마지막 줄에 '끝'을 쓰세요. "
                           "(건너뛰려면 바로 '끝')")
    if not (notes or memo or lyrics):
        print("\n감상을 만들 재료가 없어요. 유튜브 주소나 파일, 메모, 가사 중 하나는 있어야 해요.")
        return

    while True:
        print(f"\n  {josa(name, '이/가')} 생각하는 중...")
        try:
            impression, lyrics_note = write_impression(brain, rel, track, notes, memo, lyrics)
        except Exception as e:
            print(f"  ⚠ 감상을 만들지 못했어요: {e}")
            return
        print(f"\n🌟 {name}의 감상: {impression}")
        if lyrics_note:
            print(f"📝 가사 해석: {lyrics_note}")
        k = ask("\n저장(y) / 다시 생각(r) / 직접 고치기(e) / 취소(q)", True, "y").lower()
        if k == "r":
            continue
        if k == "q":
            print("저장하지 않았어요.")
            return
        if k == "e":
            impression = ask("감상 고쳐 쓰기", True, impression)
            lyrics_note = ask("가사 해석 고쳐 쓰기", default=lyrics_note)
        break
    brain.music.add_impression(rel["id"], track, impression, lyrics_note, notes)
    print(f"\n✅ 기억했어요. 이제 채팅에 '{rel['artist']}'나 '{rel['title']}'가 나오면 {josa(name, '이/가')} 이 감상을 떠올려요.")
    print("   가사 원문과 음원 파일은 저장하지 않았어요.")


# ------------------------------------------------------------------ end (방종)
def cmd_end(brain: Brain, args) -> None:
    from engine.broadcast import end_stream, farewell_text

    if not (brain.cfg.get("stream") or {}).get("arrival_date"):
        print("⚠ config.yaml의 stream.arrival_date(지구에 온 날)가 비어 있어서 'n일째'로 나가요.")
    if args.preview:
        print(f"\n🌙 방종인사 미리보기: {farewell_text(brain)}")
        return
    name = brain.persona.identity.get("name", "스트리머")
    text, result = end_stream(
        brain, speak=lambda t: print(f"\n🌙 {name}: {t}\n"), wait=args.wait, use_obs=not args.no_obs,
        on_tick=lambda s: print(f"   방송 종료까지 {s}초...", end="\r", flush=True))
    print(f"\n   {result}")
    make_and_notify(brain)


# ------------------------------------------------------------------ report (방송 리포트)
def make_and_notify(brain: Brain) -> None:
    from engine.report import make_report, notify

    name = brain.persona.identity.get("name", "스트리머")
    print(f"\n📋 오늘 방송 리포트를 만드는 중... (배운 것을 검색으로 확인해요)")
    path, s = make_report(brain, guess_keywords, ROOT)
    body = (f"배운 것 {s['learned']} · 시청자 기억 {s['viewer_notes']} · 보류 {s['unsure']} · "
            f"무시한 채팅 {s['ignored']} — 지울 것을 확인해 주세요")
    print(f"✅ 리포트: {path}\n   {body}")
    notify(f"{name} 방송 리포트", body, path)


def cmd_report(brain: Brain, args) -> None:
    import json

    if args.make:
        make_and_notify(brain)
        return
    raw = brain.db.get_meta("last_report")
    if not raw:
        print("아직 리포트가 없어요. 방종(end)하거나 'python main.py report --make'로 만드세요.")
        return
    rep = json.loads(raw)
    items = rep["items"]
    print(f"\n📋 마지막 리포트: {rep['path']}\n")
    if not items:
        print("   지울 수 있는 항목이 없어요.")
        return
    for d in items:
        kind = "지식" if d["kind"] == "knowledge" else "시청자 기억"
        print(f"   [{d['no']}] ({kind}) {d['label']}")
    picks = ask("\n지울 번호 (쉼표로 여러 개, 비우면 그대로 둠)")
    nos = {int(x) for x in re.findall(r"\d+", picks)}
    for d in items:
        if d["no"] not in nos:
            continue
        if d["kind"] == "knowledge":
            ok = brain.persona.remove("knowledge", d["id"])
        else:
            ok = brain.db.remove_viewer_note(d["viewer"], d["note"])
        print(f"   {'🗑 지웠어요' if ok else '이미 없어요'}: {d['label']}")
    rep["items"] = [d for d in items if d["no"] not in nos]
    brain.db.set_meta("last_report", json.dumps(rep, ensure_ascii=False))


# ------------------------------------------------------------------ diss (디스전 신청 확인)
DISS_TASK = """너는 버추얼 스트리머 '{name}'이다. {one_line}
운영자가 확인하고 허락한 디스전에서 할 랩 가사를 쓴다.

[운영자가 정한 방향]
{direction}

[절대 넘지 않는 선 — 운영자 방향과 부딪히면 이 선이 우선]
- 욕설, 비속어 금지
- 외모, 성별, 지역, 국적, 장애, 종교, 가족, 사생활을 건드리지 않는다
- 확인되지 않은 루머나 개인정보를 쓰지 않는다
- 장난스럽고 재치 있는 말싸움이다. 상대의 랩 실력, 플로우, 방송, 캐릭터 설정 같은 '무대 위의 것'만 건드린다
- 마지막 두 줄은 상대에게 보내는 리스펙트로 끝낸다

8~16줄의 랩 가사만 출력한다. 설명, 제목, 따옴표는 쓰지 않는다."""


def cmd_diss(brain: Brain, args) -> None:
    db, name = brain.db, brain.persona.identity.get("name", "스트리머")
    if args.action == "run":
        d = db.diss_get(args.id) if args.id else None
        if not d or d["status"] != "ready":
            sys.exit("준비 완료(ready)된 디스전 번호를 적어주세요. 목록: python main.py diss")
        print(f"\n🎤 {name}의 디스 (#{d['id']}, 신청: {d['viewer']})\n\n{d['verse']}\n")
        db.diss_update(d["id"], status="done")
        return
    if args.action == "list":
        rows = db.diss_list()
        print("\n🎤 디스전 신청 목록 (최근 순)\n")
        label = {"pending": "확인 대기", "ready": "준비 완료", "done": "실행함", "rejected": "거절"}
        for d in rows:
            print(f"   #{d['id']} [{label.get(d['status'], d['status'])}] {d['viewer']}: {d['chat']}")
        if not rows:
            print("   없어요.")
        return
    pending = db.diss_list("pending")
    if not pending:
        print("확인을 기다리는 디스전 신청이 없어요. (전체 목록: python main.py diss list)")
        return
    print(f"\n🎤 디스전 신청 확인 — {josa(name, '은/는')} 운영자가 허락한 디스전만 해요\n")
    for d in pending:
        print("-" * 60)
        print(f"#{d['id']} [{d['ts']}] {d['viewer']}: {d['chat']}")
        k = ask("허락하고 준비(y) / 거절(r) / 넘기기(s) / 그만(q)", True, "s").lower()
        if k == "q":
            break
        if k == "r":
            db.diss_update(d["id"], status="rejected")
            continue
        if k != "y":
            continue
        direction = ask("디스 방향 (무엇을 어떤 톤으로, 예: 상대 랩 속도를 귀엽게 놀리기, 아델리아 여신 컨셉 살리기)", True)
        me = brain.persona.identity
        while True:
            old = brain.llm.max_tokens
            brain.llm.max_tokens = max(old, 4000)
            try:
                verse = brain.llm.generate(
                    DISS_TASK.format(name=name, one_line=me.get("one_line", ""), direction=direction),
                    [{"role": "user", "content": f"상대: {d['viewer']} / 신청 채팅: {d['chat']}"}], purpose="디스")
            except Exception as e:
                print(f"   ⚠ 가사를 만들지 못했어요: {e}")
                break
            finally:
                brain.llm.max_tokens = old
            print(f"\n{verse}\n")
            c = ask("이대로 준비(y) / 다시 쓰기(r) / 직접 고치기(e) / 그만(q)", True, "y").lower()
            if c == "r":
                continue
            if c == "e":
                verse = ask_multiline("고친 가사를 붙여넣고 마지막 줄에 '끝'")
            if c in ("y", "e") and verse:
                db.diss_update(d["id"], status="ready", direction=direction, verse=verse)
                print(f"   ✅ 준비 완료! 방송에서 할 때: python main.py diss run {d['id']}")
            break


# ------------------------------------------------------------------ stats
def cmd_cost(brain: Brain, args) -> None:
    """API를 얼마나 썼는지 (config의 요금표로 계산한 대략의 금액)."""
    from engine.report import money, usage_lines
    since = brain.db.get_meta("last_report_ts") or ""
    print("\n💸 마지막 방송 리포트 이후 (= 지금 방송 중이면 이번 방송)")
    for ln in usage_lines(brain, since):
        print("  " + ln.replace("**", ""))
    rows = brain.db.usage_by_day(args.days)
    print(f"\n📅 날짜별 (최근 {args.days}일)")
    if not rows:
        print("   아직 기록이 없어요.")
    for r in rows:
        print(f"   {r['day']}  {money(brain, r['cost'] or 0)}  · 호출 {r['calls']}번")
    total = brain.db.usage_summary()
    print(f"\n   지금까지 전체: {money(brain, total['cost'])} · 호출 {total['calls']}번")
    print("   ※ 요금표(config.yaml의 llm.prices)로 계산한 대략의 금액이에요. 정확한 청구액은 Claude 콘솔에서 확인하세요.")
    print("   ※ Gemini(노래 듣기 listen)는 여기 포함되지 않아요.")


def cmd_stats(brain: Brain, args) -> None:
    p = brain.persona
    print(f"\n📊 {p.identity.get('name')}의 성장 기록")
    labels = {"rules": "원칙", "topics": "주제 정책", "knowledge": "지식", "memories": "기억",
              "examples": "응대 예시", "lessons": "배운 교훈"}
    for sec, label in labels.items():
        print(f"   {label}: {len(p.items(sec))}개")
    for k, v in brain.db.stats().items():
        print(f"   {k}: {v}")


def main() -> None:
    ap = argparse.ArgumentParser(description="AI 버추얼 스트리머 두뇌")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("chat"); c.add_argument("--show", action="store_true", help="떠올린 것 표시")
    c.add_argument("--test", action="store_true", help="테스트 모드: 아무것도 배우거나 저장하지 않음")
    i = sub.add_parser("inspect"); i.add_argument("chat"); i.add_argument("--viewer", default="테스트시청자")
    i.add_argument("--full", action="store_true", help="AI에게 넘어가는 지시문 전체 보기")
    t = sub.add_parser("teach"); t.add_argument("section")
    r = sub.add_parser("review"); r.add_argument("--limit", type=int, default=20)
    sub.add_parser("stats")
    s = sub.add_parser("songs", help="노래 신청 목록 보기/정리")
    s.add_argument("action", nargs="?", default="list", choices=["list", "all", "done", "skip", "wait"])
    s.add_argument("id", nargs="?", type=int)
    s.add_argument("memo", nargs="*", help="메모 (예: 유튜브 링크)")
    co = sub.add_parser("cost", help="API 사용량과 대략의 비용 보기")
    co.add_argument("--days", type=int, default=14)
    idp = sub.add_parser("ideas", help="시청자 콘텐츠 요청(이거 해줘) 보기/정리")
    idp.add_argument("action", nargs="?", default="list", choices=["list", "all", "done", "skip", "wait"])
    idp.add_argument("id", nargs="?", type=int)
    idp.add_argument("memo", nargs="*")
    rps = sub.add_parser("raps", help="하루가 쓴 랩 가사 보기/보관")
    rps.add_argument("action", nargs="?", default="list", choices=["list", "show", "keep", "unkeep", "kept"])
    rps.add_argument("id", nargs="?", type=int)
    lr = sub.add_parser("learn", help="시청자에게 배운 것 승인하기")
    lr.add_argument("--limit", type=int, default=30)
    rl = sub.add_parser("releases", help="힙합 발매 정보 모으기/추가/보기")
    rl.add_argument("action", nargs="?", default="list", choices=["list", "fetch", "add"])
    rl.add_argument("query", nargs="?", help="list에서 검색할 가수나 제목")
    rl.add_argument("--days", type=int, default=14, help="fetch: 최근 며칠을 훑을지")
    rl.add_argument("--limit", type=int, default=30)
    li = sub.add_parser("listen", help="유튜브 주소나 음원/뮤비 파일을 듣고 하루의 감상 남기기")
    li.add_argument("source", nargs="?", help="유튜브 주소 또는 파일 경로 (비우면 메모와 가사만으로)")
    rp = sub.add_parser("report", help="방송 리포트에서 지울 것 지우기")
    rp.add_argument("--make", action="store_true", help="지금 리포트 만들기 (방종 없이)")
    ds = sub.add_parser("diss", help="디스전 신청 확인하고 준비하기")
    ds.add_argument("action", nargs="?", default="check", choices=["check", "list", "run"])
    ds.add_argument("id", nargs="?", type=int)
    e = sub.add_parser("end", help="방종인사 후 대기했다가 OBS 방송 끄기")
    e.add_argument("--preview", action="store_true", help="인사말만 보기 (기다리거나 끄지 않음)")
    e.add_argument("--no-obs", action="store_true", help="OBS는 건드리지 않기")
    e.add_argument("--wait", type=float, help="대기 시간(초). 비우면 config의 end_wait_seconds")
    # --free 는 어느 명령 뒤에 붙여도 된다 (무료 연습용 연결 사용)
    load_user_env()
    free = "--free" in sys.argv
    args = ap.parse_args([a for a in sys.argv[1:] if a != "--free"])

    try:
        brain = Brain(ROOT, test=getattr(args, "test", False), free=free)
    except Exception as e:  # 설정 파일 실수 등은 알아보기 쉽게
        sys.exit(f"시작할 수 없어요: {e}")
    {"chat": cmd_chat, "inspect": cmd_inspect, "teach": cmd_teach,
     "review": cmd_review, "stats": cmd_stats, "songs": cmd_songs, "end": cmd_end,
     "releases": cmd_releases, "listen": cmd_listen, "learn": cmd_learn,
     "report": cmd_report, "diss": cmd_diss, "ideas": cmd_ideas, "raps": cmd_raps, "cost": cmd_cost}[args.cmd](brain, args)


if __name__ == "__main__":
    main()
