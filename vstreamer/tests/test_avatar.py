"""아바타 연결 + 자동 리깅 규칙 테스트 (가짜 화면 서버). python -I -X utf8 test_avatar.py <복사본>"""
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
from engine.avatar import EXPRESSIONS, Avatar, guess_expression, talk_seconds  # noqa: E402

ok = fail = 0


def check(name, cond, info=""):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(f"  {'✓' if cond else '✗'} {name}" + ("" if cond else f"  {info}"))


# ── 표정 고르기 ──
cases = [
    ("하루 삐진다~ 하루는 이뻐만 해줘~", "pout"),
    ("거짓말! 안 믿겨! 대단한데!", "surprised"),
    ("많이 힘들었겠다… 하루가 토닥토닥 해줄게", "sad"),
    ("하루는 팬분들과 연애하는 중인걸요?", "shy"),
    ("Ready to Die는 비기 최고의 앨범이야!!", "excited"),
    ("하하이~ 민트님! 하루의 새로운 별이 되어줘서 고마워!", "smile"),
    ("오늘 날씨는 흐리대요.", "neutral"),
    ("", "neutral"),
]
for text, want in cases:
    got = guess_expression(text)
    check(f"표정 {want}: {text[:14] or '(빈 글)'}", got == want, got)
check("모든 표정 이름이 화면과 같음", set(EXPRESSIONS) == {"neutral", "smile", "excited", "pout", "surprised", "sad", "shy"})
check("말하는 시간: 14글자 ≈ 2초", talk_seconds("안녕하세요 하루에요 반가워요요") == 2.0, talk_seconds("안녕하세요 하루에요 반가워요요"))
check("말하는 시간: 짧아도 0.8초", talk_seconds("응") == 0.8)
check("말하는 시간: 길어도 20초", talk_seconds("가" * 500) == 20.0)

# ── 꺼진 설정 / 꺼진 화면 ──
check("enabled=false면 안 보냄", Avatar({"enabled": False}).send("smile") is False)
t0 = time.time()
off = Avatar({"enabled": True, "url": "http://127.0.0.1:9", "timeout": 0.5})
check("화면이 꺼져 있어도 오류 없이 False", off.react("하하이~") is False and off.connected is False)
check("꺼진 화면 때문에 오래 멈추지 않음", time.time() - t0 < 2, time.time() - t0)

# ── 가짜 화면 서버로 보내기 ──
got = []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        got.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        body = b'{"ok": true, "screens": 1}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
av = Avatar({"enabled": True, "url": f"http://127.0.0.1:{srv.server_address[1]}/"})
check("화면으로 보내기 성공", av.react("하하이~ 반가워요!") is True and av.connected is True)
path, body = got[-1]
check("주소 /api/avatar", path == "/api/avatar", path)
check("표정 + 말하는 시간 + 유지 시간", body.get("expression") == "smile" and body.get("seconds") and body.get("hold") > body["seconds"], body)
av.react("힙합 최고!!", audio="C:/voice/a.wav")
check("목소리 파일이 있으면 시간 대신 파일", got[-1][1].get("audio") == "C:/voice/a.wav" and "seconds" not in got[-1][1], got[-1][1])
check("목소리 파일이 있으면 대사 글자는 안 보냄", "text" not in got[-1][1], got[-1][1])
av.react("안녕하세요 하루예요")
check("대사 글자도 보냄 (모음대로 입 모양)", got[-1][1].get("text") == "안녕하세요 하루예요", got[-1][1])
srv.shutdown()

# ── 자동 리깅 규칙 (저장소의 auto_rig 폴더) ──
rig_dir = Path(__file__).resolve().parents[2] / "auto_rig"
if rig_dir.exists():
    sys.path.insert(0, str(rig_dir))
    from rules import auto_rig, guess_role, guess_side  # noqa: E402
    roles = {
        "속눈썹 L": "lash", "눈썹 R": "brow", "눈 흰자 L": "eye_white", "눈동자": "iris", "감은눈": "eye_closed",
        "입 벌림": "mouth_open", "입": "mouth", "앞머리": "front_hair", "Back Hair": "back_hair",
        "前髪": "front_hair", "머리핀 (고리)": "accessory", "얼굴": "face", "몸 (드레스)": "body", "왼눈": "eye",
        "레이어 1": "other",
        # See-through 이름
        "front hair": "front_hair", "back hair": "back_hair", "irides-l": "iris", "eyewhite-r": "eye_white",
        "eyelash-l": "lash", "eyebrow-r": "brow", "headwear": "accessory", "earwear": "accessory",
        "ears": "ear", "topwear": "body", "bottomwear": "skirt", "handwear-0": "arm", "neckwear": "accessory",
        "neck": "neck", "face": "face", "nose": "nose", "mouth": "mouth",
    }
    for name, want in roles.items():
        check(f"레이어 역할 '{name}' → {want}", guess_role(name, []) == want, guess_role(name, []))
    check("폴더 이름으로 역할", guess_role("레이어 3", ["머리", "앞머리"]) == "front_hair")
    check("왼/오른 이름", guess_side("눈동자 왼쪽", []) == "L" and guess_side("eye_R", []) == "R")
    check("See-through 왼/오른 (-l, -r)", guess_side("irides-l", []) == "L" and guess_side("eyewhite-r", []) == "R")
    ls = [{"name": "얼굴", "folders": [], "bbox": [300, 200, 700, 600]},
          {"name": "눈동자", "folders": [], "bbox": [350, 380, 420, 450]},
          {"name": "눈동자", "folders": [], "bbox": [580, 380, 650, 450]}]
    a = auto_rig(ls, 1000, 1400)
    check("이름에 왼/오른 없으면 위치로", [x["side"] for x in ls[1:]] == ["L", "R"], [x["side"] for x in ls])
    check("머리 중심 = 얼굴 가운데", a["head_center"] == [500.0, 400.0], a)

    from auto_rig import make_event  # noqa: E402
    check("화면 명령: 표정", make_event({"expression": "pout"}) == {"expression": "pout"})
    for bad in ({"expression": "angry!"}, {}, {"audio": "C:/없는파일.wav"}, {"audio": __file__}, [1]):
        try:
            make_event(bad)
            check(f"잘못된 명령 거절 {bad}", False)
        except ValueError:
            check(f"잘못된 명령 거절 {str(bad)[:20]}", True)
    check("말하는 시간은 60초까지", make_event({"seconds": 999})["seconds"] == 60.0)
    ev = make_event({"seconds": 3, "text": "  아이우에오" + "가" * 400})
    check("대사 글자는 말하는 시간과 함께, 300자까지", ev["text"].startswith("아이우에오") and len(ev["text"]) == 300, len(ev["text"]))
    check("말하는 시간 없이 글자만 오면 무시", "text" not in make_event({"expression": "smile", "text": "안녕"}))
    for name, want in {"입 이": "mouth_i", "입 우": "mouth_u", "입 에": "mouth_e", "입 오": "mouth_o", "입 벌림": "mouth_open"}.items():
        check(f"모음 입 '{name}' → {want}", guess_role(name, []) == want, guess_role(name, []))

    from auto_rig import pin_on_bangs  # noqa: E402
    ls = [{"role": "face", "bbox": [400, 200, 600, 400]},
          {"role": "accessory", "bbox": [700, 500, 740, 540]},
          {"role": "front_hair", "bbox": [380, 150, 620, 330]},
          {"role": "mouth", "bbox": [480, 350, 520, 360]}]
    check("머리핀을 앞머리로 옮김", pin_on_bangs(ls, None, 1000, 1000) == 1)
    pin = next(x for x in ls if x["role"] == "accessory")
    check("머리핀은 앞머리 오른쪽 위에", pin["bbox"] == [540, 220, 580, 260], pin["bbox"])
    check("머리핀은 앞머리 바로 위에 그려짐", [x["role"] for x in ls] == ["face", "front_hair", "accessory", "mouth"],
          [x["role"] for x in ls])
    check("앞머리가 없으면 안 옮김", pin_on_bangs([{"role": "accessory", "bbox": [0, 0, 5, 5]}], None, 100, 100) == 0)

    # ── 원본 색 되살리기 · 고쳐 그린 그림 오려 넣기 ──
    import tempfile
    import numpy as np
    from PIL import Image, ImageDraw
    from auto_rig import _align_part, import_part, restore_original

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        rng = np.random.default_rng(1)
        base = Image.fromarray(rng.integers(0, 255, (60, 80, 3), dtype=np.uint8)).resize((160, 120))
        base.save(tmp / "orig.png")
        # 전신 그림 흉내: 원본이 (24, 40) 자리에 들어 있는 더 큰 그림을 1.5배로 키움
        full = Image.new("RGB", (160, 220), (200, 200, 200))
        full.paste(base, (0, 40))
        edited = full.copy()
        ImageDraw.Draw(edited).ellipse([70, 40 + 80, 90, 40 + 95], fill=(255, 0, 0))
        edited.resize((240, 330)).save(tmp / "edit.png")
        got = _align_part(tmp / "edit.png", tmp / "orig.png")
        d = np.abs(np.asarray(got).astype(int) - np.asarray(base).astype(int)).mean()
        check("고쳐 그린 전신 그림을 원본 자리에 맞춤", got.size == base.size and d < 20, (got.size, d))
        try:
            Image.new("RGB", (50, 300), (0, 0, 0)).save(tmp / "bad.png")
            _align_part(tmp / "bad.png", tmp / "orig.png")
            check("안 맞는 그림은 거절", False)
        except ValueError:
            check("안 맞는 그림은 거절", True)

        out = tmp / "m"
        (out / "layers").mkdir(parents=True)
        W, H = 160, 120
        Image.new("RGBA", (W, H), (250, 220, 200, 255)).save(out / "layers" / "000.png")
        Image.new("RGBA", (20, 4), (90, 30, 30, 255)).save(out / "layers" / "001.png")
        ls = [{"id": 0, "name": "body", "folders": [], "file": "000.png", "bbox": [0, 0, W, H], "role": "body", "visible": True},
              {"id": 1, "name": "mouth", "folders": [], "file": "001.png", "bbox": [70, 85, 90, 89], "role": "mouth", "visible": True}]
        orig = np.asarray(base).astype(np.float32) / 255
        restore_original(ls, out, orig, W, H)
        face = np.asarray(Image.open(out / "layers" / "000.png").convert("RGB")).astype(int)
        check("보이는 부분은 원본 색으로", np.abs(face[10:70] - np.asarray(base)[10:70]).mean() < 3)
        check("가려진 부분(입 아래)은 원래 레이어 색 그대로", np.abs(face[86, 75] - [250, 220, 200]).max() < 3, face[86, 75])
        check("위 레이어 가장자리 바로 밑도 안 건드림 (외곽선이 찍히지 않게)",
              np.abs(face[84, 75] - [250, 220, 200]).max() < 3, face[84, 75])
        # 큰 레이어(머리카락)는 원본 색으로 바꾸지 않음
        Image.new("RGBA", (40, 40), (180, 180, 200, 255)).save(out / "layers" / "009.png")
        hair = [{"id": 9, "name": "hair", "folders": [], "file": "009.png", "bbox": [0, 0, 40, 40], "role": "back_hair", "visible": True}]
        restore_original(hair, out, orig, W, H)
        hp = np.asarray(Image.open(out / "layers" / "009.png").convert("RGB")).astype(int)
        check("머리카락 같은 큰 레이어는 원본 색으로 안 바꿈", np.abs(hp[20, 20] - [180, 180, 200]).max() < 2, hp[20, 20])
        added = import_part(ls, out, orig, got, "mouth_open", W, H)
        new = ls[-1] if ls[-1]["role"] == "mouth_open" else next(x for x in ls if x["role"] == "mouth_open")
        check("벌린 입 레이어 추가 (다문 입 바로 위)", added and ls.index(new) == 2, [x["role"] for x in ls])
        bb = new["bbox"]
        import_part(ls, out, orig, got, "mouth_half", W, H)
        check("조금 벌린 입은 다문 입과 벌린 입 사이에 들어감",
              [x["role"] for x in ls][1:4] == ["mouth", "mouth_half", "mouth_open"], [x["role"] for x in ls])
        check("'조금 벌림' 이름은 벌린 입이 아니라 중간 단계로", guess_role("입 조금 벌림", []) == "mouth_half")
        ls.pop(2)
        check("달라진 곳만 오려 냄", 60 <= bb[0] <= 72 and 85 <= bb[2] <= 100 and bb[1] >= 70, bb)
        try:
            import_part(ls, out, orig, Image.fromarray((orig * 255).astype(np.uint8)), "mouth_open", W, H)
            check("달라진 곳이 없으면 알려 줌", False)
        except ValueError:
            check("달라진 곳이 없으면 알려 줌", True)

        # 안 움직이는 몸 부분(팔 · 목 · 옷) 합치기
        out2 = tmp / "m2"
        (out2 / "layers").mkdir(parents=True)
        specs = [("hair", "back_hair", (0, 0, 160, 120)), ("arm", "arm", (10, 60, 40, 120)),
                 ("neck", "neck", (60, 40, 100, 70)), ("dress", "body", (30, 60, 130, 120)), ("face", "face", (50, 10, 110, 60))]
        ls2 = []
        for i, (n, role, bb) in enumerate(specs):
            Image.new("RGBA", (bb[2] - bb[0], bb[3] - bb[1]), (100 + i * 30, 90, 90, 255)).save(out2 / "layers" / f"{i:03d}.png")
            ls2.append({"id": i, "name": n, "folders": [], "file": f"{i:03d}.png", "bbox": list(bb), "role": role, "visible": True})
        from auto_rig import merge_static_body
        n = merge_static_body(ls2, out2, 160, 120)
        check("팔 · 목 · 옷 3장을 한 장으로", n == 3 and [x["role"] for x in ls2] == ["back_hair", "body", "face"], [x["role"] for x in ls2])
        check("합친 몸 범위 = 셋을 다 덮음", ls2[1]["bbox"] == [10, 40, 130, 120], ls2[1]["bbox"])
        check("합쳐서 빠진 그림 파일은 지움", not (out2 / "layers" / "002.png").exists() and (out2 / "layers" / "001.png").exists())
else:
    print("  (auto_rig 폴더가 없어서 리깅 규칙 테스트는 건너뜀)")

print(f"\n통과 {ok}개, 실패 {fail}개")
sys.exit(1 if fail else 0)
