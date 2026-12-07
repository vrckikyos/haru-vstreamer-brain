"""하루 자동 리깅 도구 — PSD를 넣으면 레이어를 꺼내고 자동으로 리깅한 뒤 브라우저로 보여준다.

사용법 (auto_rig 폴더에서):
    python auto_rig.py 하루.psd            PSD를 변환하고 화면 열기
    python auto_rig.py 하루.psd --scale 0.5  크기를 절반으로 줄여서 변환
    python auto_rig.py                      변환해 둔 모델을 화면으로 보기만

화면 주소: http://127.0.0.1:8765/viewer/?model=모델이름
OBS용 주소: 위 주소 뒤에 &obs=1 (조절판 없이 캐릭터만, 배경 투명)
"""

import argparse
import json
import mimetypes
import queue
import re
import secrets
import sys
import threading
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from rules import DEPTH, HEAD_ROLES, ROLE_LABELS, SWAY, auto_rig

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"
PORT = 8765
MAX_SIDE = 4000  # 이보다 큰 PSD는 자동으로 줄임 (브라우저가 버벅이지 않게)
ALPHA_NOISE = 12  # 불투명도가 이보다 낮은 점(0~255)은 잡티로 보고 지움
SUPPORTED_BLEND = {"normal", "multiply", "screen", "linear_dodge", "pass_through"}

# ── 하루 두뇌 → 화면 연결 ──
# 두뇌가 POST /api/avatar 로 표정·말하기를 보내면, 열려 있는 화면(브라우저 · OBS)에 바로 전달함.
EXPRESSIONS = {"neutral", "smile", "excited", "pout", "surprised", "sad", "shy"}
AUDIO_EXT = {".wav", ".mp3", ".ogg", ".m4a", ".webm"}
LISTENERS = set()
LISTENERS_LOCK = threading.Lock()
AUDIO = {}  # 토큰 → 소리 파일 경로 (두뇌가 보낸 파일만 내보냄)


def broadcast(event):
    with LISTENERS_LOCK:
        for q in list(LISTENERS):
            q.put(event)
        return len(LISTENERS)


def make_event(data):
    """두뇌가 보낸 값을 검사해서 화면에 보낼 명령으로 만든다. 잘못된 값이면 ValueError."""
    if not isinstance(data, dict):
        raise ValueError("JSON 객체가 아니에요")
    ev = {}
    expr = data.get("expression")
    if expr is not None:
        if expr not in EXPRESSIONS:
            raise ValueError(f"모르는 표정: {expr} (가능: {', '.join(sorted(EXPRESSIONS))})")
        ev["expression"] = expr
    if data.get("seconds") is not None:
        ev["seconds"] = max(0.0, min(60.0, float(data["seconds"])))
    if data.get("hold") is not None:
        ev["hold"] = max(0.0, min(60.0, float(data["hold"])))
    if data.get("audio"):
        p = Path(str(data["audio"]))
        if p.suffix.lower() not in AUDIO_EXT or not p.is_file():
            raise ValueError(f"소리 파일을 못 찾았거나 지원하지 않는 형식이에요: {p.name}")
        token = secrets.token_hex(8)
        AUDIO[token] = p
        if len(AUDIO) > 50:  # 오래된 것부터 잊기
            AUDIO.pop(next(iter(AUDIO)))
        ev["audio"] = f"/api/audio/{token}{p.suffix.lower()}"
    # 대사 글자 (소리 파일이 없을 때 글자의 모음대로 입 모양을 바꿈)
    if data.get("text") and ev.get("seconds"):
        ev["text"] = str(data["text"]).strip()[:300]
    if not ev:
        raise ValueError("expression, seconds, audio 중 하나는 있어야 해요")
    return ev


def safe_name(name):
    name = re.sub(r'[\\/:*?"<>|]', "_", name).strip(" .")
    return name or "model"


def fix_name(text):
    """일부 프로그램은 한글 이름을 깨진 글자(맥 로만)로 저장함 → 되살리기."""
    try:
        fixed = text.encode("mac_roman").decode("utf-8")
        return fixed if fixed != text else text
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def synth_mouth_open(layers, out):
    """벌린 입 레이어가 없으면 다문 입 위치에 맞춰 애니메이션풍 벌린 입(입 안 + 혀)을 그려 넣는다."""
    from PIL import Image, ImageDraw

    if any(ly["role"] == "mouth_open" for ly in layers):
        return False
    mouths = [ly for ly in layers if ly["role"] == "mouth"]
    faces = [ly for ly in layers if ly["role"] == "face"]
    if not mouths:
        return False
    m = mouths[0]
    l, t, r, b = m["bbox"]
    face_w = (faces[0]["bbox"][2] - faces[0]["bbox"][0]) if faces else (r - l) * 5
    w = max(r - l, face_w * 0.16) * 0.85
    h = w * 0.7
    cx, top = (l + r) / 2, (t + b) / 2 - h * 0.15
    # 입선 색을 조금 어둡게 해서 테두리로 씀
    line = Image.open(out / "layers" / m["file"]).convert("RGBA")
    px = [p for p in getattr(line, "get_flattened_data", line.getdata)() if p[3] > 128]
    edge = tuple(int(c * 0.8) for c in min(px, key=lambda p: sum(p[:3]))[:3]) if px else (110, 50, 60)

    S = 8  # 크게 그린 뒤 줄여서 테두리를 부드럽게
    pad = 2
    W2, H2 = int((w + pad * 2) * S), int((h + pad * 2) * S)
    img = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    box = [pad * S, pad * S, (pad + w) * S, (pad + h) * S]
    d.chord(box, 0, 180, fill=(125, 40, 55, 255))                      # 입 안 (아래 반달)
    d.rectangle([box[0], box[1], box[2], box[1] + h * S * 0.5], fill=(125, 40, 55, 255))
    d.ellipse([box[0] + w * S * 0.2, box[1] + h * S * 0.45, box[2] - w * S * 0.2, box[3] + h * S * 0.15],
              fill=(225, 120, 130, 255))                               # 혀
    mask = Image.new("L", (W2, H2), 0)
    ImageDraw.Draw(mask).ellipse([box[0], box[1] - h * S * 0.35, box[2], box[3]], fill=255)
    img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (W2, H2), 0), mask))
    ImageDraw.Draw(img).arc([box[0], box[1] - h * S * 0.35, box[2], box[3]], 0, 180, fill=edge + (255,), width=max(1, S))
    img = img.resize((max(1, W2 // S), max(1, H2 // S)), Image.LANCZOS)

    idx = max(ly["id"] for ly in layers) + 1  # 합쳐서 빠진 번호와 겹치지 않게
    fname = f"{idx:03d}.png"
    img.save(out / "layers" / fname)
    new = {"id": idx, "name": "입 벌림 (자동)", "folders": m["folders"], "file": fname,
           "bbox": [round(cx - w / 2 - pad, 1), round(top - pad, 1), round(cx - w / 2 - pad + img.width, 1),
                    round(top - pad + img.height, 1)],
           "visible": True, "blend": "normal", "role": "mouth_open", "side": None,
           "depth": m.get("depth", 0.6), "sway": 0.0, "auto": True}
    layers.insert(layers.index(m) + 1, new)  # 다문 입 바로 위에 그림
    return True


HIDDEN_AT_REST = {"mouth_open", "mouth_half", "mouth_i", "mouth_u", "mouth_e", "mouth_o", "mouth_inner", "eye_closed"}  # 평소엔 안 보이는 레이어
# 원본 색으로 되돌리는 작은 부분 (AI가 모양을 바꾸기 쉬운 곳). 몸 · 머리카락 · 얼굴 같은 큰 레이어는 제외
RESTORE_ROLES = {"iris", "eye_white", "eye", "lash", "brow", "accessory", "mouth", "body"}
# 화면에서 따로 움직이지 않는 몸 부분 → 한 장으로 합침 (나눠 두면 경계선만 보임. 전문 Live2D도 안 움직이는 곳은 안 나눔)
STATIC_BODY_ROLES = {"body", "neck", "arm"}


def merge_static_body(layers, out, W, H):
    """팔 · 목 · 옷(몸)이 바로 붙어 있는 레이어들을 한 장으로 합친다. 합친 개수를 돌려줌."""
    from PIL import Image

    idx = [i for i, ly in enumerate(layers) if ly["role"] in STATIC_BODY_ROLES and ly.get("visible", True)
           and not ly.get("manual")]
    if len(idx) < 2:
        return 0
    # 몸 레이어가 들어 있는, 사이에 다른 레이어가 끼지 않은 연속 구간만
    body_i = next((i for i in idx if layers[i]["role"] == "body"), idx[-1])
    run = [body_i]
    while run[0] - 1 in idx:
        run.insert(0, run[0] - 1)
    while run[-1] + 1 in idx:
        run.append(run[-1] + 1)
    if len(run) < 2:
        return 0
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for i in run:
        ly = layers[i]
        l, t, r, b = (int(round(v)) for v in ly["bbox"])
        im = Image.open(out / "layers" / ly["file"]).convert("RGBA").resize((max(1, r - l), max(1, b - t)))
        part = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        part.paste(im, (l, t))
        canvas.alpha_composite(part)
    bb = canvas.getbbox()
    first = layers[run[0]]
    canvas.crop(bb).save(out / "layers" / first["file"])
    for i in run[1:]:
        (out / "layers" / layers[i]["file"]).unlink(missing_ok=True)
    merged = dict(first, name="몸 (옷 · 팔 · 목 합침)", role="body", side=None, bbox=list(bb),
                  depth=DEPTH.get("body", 0.0), sway=0.0, merged=[layers[i]["name"] for i in run])
    layers[run[0]:run[-1] + 1] = [merged]
    return len(run)


def _place(out, ly, W, H):
    """레이어 그림을 전체 화면 크기 배열(RGBA, 0~1)에 제자리에 놓아서 돌려준다."""
    import numpy as np
    from PIL import Image

    l, t, r, b = (int(round(v)) for v in ly["bbox"])
    im = Image.open(out / "layers" / ly["file"]).convert("RGBA").resize((max(1, r - l), max(1, b - t)))
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.paste(im, (l, t))  # 그대로 옮겨 놓기 (투명도 포함)
    return np.asarray(canvas).astype(np.float32) / 255.0


def load_original(path, W, H):
    """원본 그림(AI에 넣었던 한 장짜리)을 모델 크기로 맞춰 읽는다. 비율이 다르면 None."""
    import numpy as np
    from PIL import Image

    im = Image.open(path).convert("RGB")
    if abs(im.width / im.height - W / H) > 0.01:
        return None, f"원본 그림 비율({im.width}×{im.height})이 PSD({W}×{H})와 달라서 원본 색 되살리기를 건너뜀"
    return np.asarray(im.resize((W, H), Image.LANCZOS)).astype(np.float32) / 255.0, None


def restore_original(layers, out, orig, W, H):
    """AI가 레이어를 나누면서 눈동자 · 머리핀 같은 작은 부분의 모양을 바꿔 그림 →
    그런 '작은 부분'만, 평소 화면에서 보이는 곳을 원본 그림의 색으로 되돌린다.
    큰 레이어(몸 · 머리카락 · 얼굴)는 건드리지 않음: 원본엔 위에 겹친 머리카락의 외곽선이 같이 그려져 있어서,
    그대로 찍으면 머리카락이 움직일 때 외곽선만 남아 보임 (2026-12-06 실제로 생긴 문제)."""
    import numpy as np
    from PIL import Image, ImageFilter

    shown = [ly for ly in layers if ly.get("visible", True) and ly["role"] not in HIDDEN_AT_REST]
    remain = np.ones((H, W), np.float32)  # 위에서부터 내려오며 '아직 안 가려진 정도'
    for ly in reversed(shown):  # 맨 위(앞) 레이어부터
        arr = _place(out, ly, W, H)
        a = arr[..., 3]
        contrib = a * remain          # 완성 그림에서 이 레이어가 보이는 정도
        # 위 레이어들이 덮는 곳 + 그 가장자리 몇 픽셀 (위 레이어의 외곽선이 찍히지 않게)
        above = np.asarray(Image.fromarray(((1 - remain) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(7)))
        above = above.astype(np.float32) / 255
        remain *= (1 - a)
        if ly["role"] not in RESTORE_ROLES:
            continue
        w = np.clip((contrib - 0.35) / 0.5, 0, 1)
        w = w * w * (3 - 2 * w)
        w *= np.clip((0.12 - above) / 0.1, 0, 1)
        if w.max() <= 0:
            continue
        l, t, r, b = (int(round(v)) for v in ly["bbox"])
        if l < 0 or t < 0 or r > W or b > H:
            continue  # 그림 밖으로 삐져나간 레이어는 건드리지 않음
        rgb = arr[..., :3] * (1 - w[..., None]) + orig * w[..., None]
        piece = np.dstack([rgb, a])[t:b, l:r]
        img = Image.fromarray((piece * 255 + 0.5).astype(np.uint8), "RGBA")
        with Image.open(out / "layers" / ly["file"]) as src:
            size = src.size
        if img.size != size:
            img = img.resize(size, Image.LANCZOS)
        img.save(out / "layers" / ly["file"])


def capture_glow(layers, out, orig, W, H):
    """머리핀 같은 장식 주변의 빛(번짐)은 AI가 레이어로 안 나눠 줘서 사라짐 →
    원본과 지금 완성 그림의 차이만큼을 '빛'으로 장식 레이어에 붙여 함께 움직이게 한다."""
    import numpy as np
    from PIL import Image

    shown = [ly for ly in layers if ly.get("visible", True) and ly["role"] not in HIDDEN_AT_REST]
    comp = np.zeros((H, W, 3), np.float32)
    for ly in shown:  # 지금 완성 그림 (평소 모습)
        arr = _place(out, ly, W, H)
        a = arr[..., 3:4]
        comp = comp * (1 - a) + arr[..., :3] * a
    done = 0
    for ly in layers:
        if ly["role"] != "accessory" or not ly.get("visible", True):
            continue
        l, t, r, b = (int(round(v)) for v in ly["bbox"])
        g = int(max(6, 0.3 * max(r - l, b - t)))
        L, T, R, B = max(0, l - g), max(0, t - g), min(W, r + g), min(H, b + g)
        acc = _place(out, ly, W, H)[T:B, L:R]
        o, c = orig[T:B, L:R], comp[T:B, L:R]
        # 빛 = 원본이 더 밝고(특히 파랗게) 빛나는 곳만. 머리카락 모양 차이(어둡거나 결이 다른 곳)는 안 가져옴
        d = o - c
        bright = np.minimum(d.mean(axis=2), d[..., 2])
        alpha = np.clip((bright - 0.03) / 0.2, 0, 1)
        # 장식에서 멀어질수록 0으로 (네모난 자국이 안 남게)
        from PIL import ImageFilter
        near = Image.fromarray((acc[..., 3] * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))
        near = np.asarray(near.filter(ImageFilter.GaussianBlur(g / 2.5))).astype(np.float32) / 255
        alpha *= np.clip(near * 3, 0, 1)
        alpha[acc[..., 3] > 0.5] = 0  # 장식 자체 자리는 이미 있음
        if alpha.max() < 0.2:
            continue
        safe = np.maximum(alpha, 1e-3)[..., None]
        rgb = np.clip((o - c * (1 - alpha[..., None])) / safe, 0, 1)
        glow = np.dstack([rgb, alpha])
        # 빛 위에 원래 장식을 얹어서 한 장으로
        a2 = acc[..., 3:4]
        out_a = a2 + glow[..., 3:4] * (1 - a2)
        out_rgb = (acc[..., :3] * a2 + glow[..., :3] * glow[..., 3:4] * (1 - a2)) / np.maximum(out_a, 1e-4)
        img = Image.fromarray((np.dstack([out_rgb, out_a]) * 255 + 0.5).astype(np.uint8), "RGBA")
        bb = img.getbbox()
        if not bb:
            continue
        img.crop(bb).save(out / "layers" / ly["file"])
        ly["bbox"] = [L + bb[0], T + bb[1], L + bb[2], T + bb[3]]
        done += 1
    return done


def clean_under_mouth(layers, out):
    """AI가 나눈 얼굴 레이어엔 입 자리에 흐린 입선 흔적이 남아 있음 →
    입이 움직이면(웃음 · 벌림) 그 흔적이 보이므로, 입 밑을 주변 피부색으로 칠해 둔다."""
    import numpy as np
    from PIL import Image

    face = next((ly for ly in layers if ly["role"] == "face"), None)
    mouth = next((ly for ly in layers if ly["role"] == "mouth"), None)
    if not face or not mouth:
        return False
    path = out / "layers" / face["file"]
    img = Image.open(path).convert("RGBA")
    fl, ft, fr, fb = face["bbox"]
    sx, sy = img.width / max(1, fr - fl), img.height / max(1, fb - ft)
    ml, mt, mr, mb = mouth["bbox"]
    pad = max(3, (mb - mt) * 0.6)
    x0, y0 = int((ml - pad - fl) * sx), int((mt - pad - ft) * sy)
    x1, y1 = int((mr + pad - fl) * sx) + 1, int((mb + pad - ft) * sy) + 1
    ring = int(pad) + 4
    arr = np.asarray(img).astype(np.float32)
    H, W = arr.shape[:2]
    if x0 - ring < 0 or y0 - ring < 0 or x1 + ring > W or y1 + ring > H:
        return False
    outer = arr[y0 - ring:y1 + ring, x0 - ring:x1 + ring].reshape(-1, 4)
    inner = np.zeros((y1 - y0 + 2 * ring, x1 - x0 + 2 * ring), bool)
    inner[ring:-ring, ring:-ring] = True
    skin = outer[~inner.reshape(-1)]
    skin = skin[skin[:, 3] > 200]
    if len(skin) < 10:
        return False
    color = np.median(skin[:, :3], axis=0)
    # 가운데는 피부색으로, 가장자리는 원래 색과 부드럽게 섞기
    yy, xx = np.mgrid[y0:y1, x0:x1]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    d = np.maximum(np.abs(xx - cx) / ((x1 - x0) / 2), np.abs(yy - cy) / ((y1 - y0) / 2))
    k = np.clip((1 - d) / 0.35, 0, 1)[..., None]
    arr[y0:y1, x0:x1, :3] = arr[y0:y1, x0:x1, :3] * (1 - k) + color * k
    Image.fromarray(arr.astype(np.uint8), "RGBA").save(path)
    return True


def _align_part(part_path, orig_path):
    """PixAI 등에서 고쳐 그린 그림을 원본 그림 위치에 맞춘다.
    같은 크기 / 같은 비율(크기만 다름) / 원본을 잘라낸 더 큰 그림(전신 그림 등) 모두 됨."""
    import numpy as np
    from PIL import Image

    part = Image.open(part_path).convert("RGB")
    orig = Image.open(orig_path).convert("RGB")
    if abs(part.width / part.height - orig.width / orig.height) < 0.01:
        return part.resize(orig.size, Image.LANCZOS)
    small = 4
    o = np.asarray(orig.convert("L").resize((orig.width // small, orig.height // small))).astype(np.float32)
    best = None
    for s in sorted({1.0, orig.width / part.width, orig.height / part.height}):
        pw, ph = round(part.width * s), round(part.height * s)
        if pw < orig.width or ph < orig.height:
            continue
        p = np.asarray(part.convert("L").resize((pw // small, ph // small))).astype(np.float32)
        for y in range(0, p.shape[0] - o.shape[0] + 1):
            for x in range(0, p.shape[1] - o.shape[1] + 1):
                err = np.abs(p[y:y + o.shape[0], x:x + o.shape[1]] - o).mean()
                if best is None or err < best[0]:
                    best = (err, s, x * small, y * small)
    if best is None or best[0] > 25:
        raise ValueError(f"'{Path(part_path).name}'이 원본 그림과 안 맞아요. 원본을 그대로 두고 입/눈만 고쳐 그린 그림을 넣어 주세요.")
    _, s, x0, y0 = best
    big = part.resize((round(part.width * s), round(part.height * s)), Image.LANCZOS)
    # 4픽셀 단위로 찾았으니 주변을 한 번 더 세밀하게
    o_full = np.asarray(orig.convert("L")).astype(np.float32)
    b_full = np.asarray(big.convert("L")).astype(np.float32)
    fine = []
    for dy in range(-small, small + 1):
        for dx in range(-small, small + 1):
            x, y = x0 + dx, y0 + dy
            if 0 <= x <= big.width - orig.width and 0 <= y <= big.height - orig.height:
                win = b_full[y:y + orig.height:2, x:x + orig.width:2]
                fine.append((np.abs(win - o_full[::2, ::2]).mean(), x, y))
    _, x0, y0 = min(fine)
    return big.crop((x0, y0, x0 + orig.width, y0 + orig.height))


def _keep_near(m, core):
    """달라진 점들 중 '입/눈 자리(core)'에 붙어 있는 덩어리만 남긴다.
    (AI가 턱선 · 머리카락도 살짝 다시 그려서, 그 조각까지 오려 오면 고개를 돌릴 때 떠다님)"""
    import numpy as np
    from PIL import Image, ImageFilter

    H, W = m.shape
    grown = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))) > 0
    l, t, r, b = (int(v) for v in core)
    keep = np.zeros_like(grown)
    stack = [(y, x) for y in range(max(0, t), min(H, b + 1)) for x in range(max(0, l), min(W, r + 1)) if grown[y, x]]
    for y, x in stack:
        keep[y, x] = True
    while stack:
        y, x = stack.pop()
        for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= yy < H and 0 <= xx < W and grown[yy, xx] and not keep[yy, xx]:
                keep[yy, xx] = True
                stack.append((yy, xx))
    return m * keep


# 고쳐 그린 입 그림 종류 → 레이어 이름 ('아'는 벌린 입)
MOUTH_KINDS = {"mouth_open": "입 벌림 (그림)", "mouth_half": "입 조금 벌림 (그림)",
               "mouth_i": "입 이 (그림)", "mouth_u": "입 우 (그림)", "mouth_e": "입 에 (그림)", "mouth_o": "입 오 (그림)"}


def import_part(layers, out, orig, part_img, kind, W, H):
    """고쳐 그린 그림(입 벌림 / 눈 감음)과 원본의 '달라진 부분'만 오려서 새 레이어로 넣는다."""
    import numpy as np
    from PIL import Image, ImageFilter

    part = np.asarray(part_img.resize((W, H), Image.LANCZOS)).astype(np.float32) / 255.0
    diff = np.abs(part - orig).max(axis=2)
    face = next((ly["bbox"] for ly in layers if ly["role"] == "face"), None)
    face_w = (face[2] - face[0]) if face else W * 0.2

    def box_of(roles, side=None):
        bs = [ly["bbox"] for ly in layers if ly["role"] in roles and (side is None or ly.get("side") == side)]
        if not bs:
            return None
        return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]

    regions = []  # (이름, 역할, 쪽, 찾을 범위, 넣을 자리(이 레이어 위), 원래 입/눈 자리)
    if kind in MOUTH_KINDS:
        m = box_of({"mouth"})
        if not m:
            raise ValueError("다문 입 레이어가 없어서 벌린 입 자리를 못 찾았어요")
        cx, cy = (m[0] + m[2]) / 2, (m[1] + m[3]) / 2
        hw = max((m[2] - m[0]) * 1.1, face_w * 0.17)
        top = cy - face_w * 0.16
        nose = box_of({"nose"})
        if nose and nose[3] < cy:
            top = max(top, nose[3] + 2)  # 코까지 오려 오면 코가 두 개로 보임
        regions.append((MOUTH_KINDS[kind], kind, None,
                        [cx - hw, top, cx + hw, cy + face_w * 0.28], {"mouth"}, m))
    else:
        for side in ("L", "R"):
            e = box_of({"eye", "eye_white", "iris", "lash"}, side)
            if not e:
                continue
            w, h = e[2] - e[0], e[3] - e[1]
            regions.append((f"감은 눈 {side} (그림)", "eye_closed", side,
                            [e[0] - w * 0.2, e[1] - h * 0.5, e[2] + w * 0.2, e[3] + h * 0.6], {"lash", "eye", "iris"}, e))
        if not regions:
            raise ValueError("눈 레이어가 없어서 감은 눈 자리를 못 찾았어요")

    added = []
    for name, role, side, (l, t, r, b), after, core in regions:
        l, t, r, b = max(0, int(l)), max(0, int(t)), min(W, int(r) + 1), min(H, int(b) + 1)
        m = np.zeros((H, W), np.float32)
        m[t:b, l:r] = (diff[t:b, l:r] > 0.11).astype(np.float32)
        m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(3))) > 0  # 잡티 지우기
        m = _keep_near(m.astype(np.float32), core)
        mask = Image.fromarray((m * 255).astype(np.uint8), "L")
        mask = mask.filter(ImageFilter.MaxFilter(9))  # 조금 넓혀서 테두리까지
        mask = mask.filter(ImageFilter.GaussianBlur(1.5))
        # 찾을 범위 가장자리는 부드럽게 사라지게
        edge = Image.new("L", (W, H), 0)
        edge.paste(255, (l + 3, t + 3, r - 3, b - 3))
        mask = Image.fromarray(np.minimum(np.asarray(mask), np.asarray(edge.filter(ImageFilter.GaussianBlur(3)))))
        bb = mask.point(lambda a: 0 if a < ALPHA_NOISE else a).getbbox()
        if bb is None:
            raise ValueError(f"'{name}': 원본과 달라진 곳이 없어요. 입/눈을 고친 그림이 맞는지 확인해 주세요.")
        img = Image.fromarray((part * 255 + 0.5).astype(np.uint8), "RGB").convert("RGBA")
        img.putalpha(mask)
        img = img.crop(bb)
        idx = max(ly["id"] for ly in layers) + 1
        fname = f"{idx:03d}.png"
        img.save(out / "layers" / fname)
        base = [ly for ly in layers if ly["role"] in after and (side is None or ly.get("side") == side)]
        pos = max(layers.index(x) for x in base) + 1 if base else len(layers)
        new = {"id": idx, "name": name, "folders": [], "file": fname,
               "bbox": [bb[0], bb[1], bb[2], bb[3]], "visible": True, "blend": "normal",
               "role": role, "side": side, "depth": DEPTH.get(role, 0.6), "sway": 0.0, "from_image": True}
        layers.insert(pos, new)
        added.append(name)
    return added


def pin_on_bangs(layers, out, W, H):
    """머리 장식을 따로 빼서 앞머리 오른쪽 위(화면 기준)에 붙인다.
    앞머리보다 위에 그려지고, 화면에서는 앞머리를 따라 움직인다 (밑에 있는 머리카락에 붙는 규칙)."""
    fronts = [ly for ly in layers if ly["role"] == "front_hair" and ly.get("visible", True)]
    face = next((ly["bbox"] for ly in layers if ly["role"] == "face"), None)
    pins = [ly for ly in layers if ly["role"] == "accessory" and ly.get("visible", True)]
    if not fronts or not face or not pins:
        return 0
    fw, fh = face[2] - face[0], face[3] - face[1]
    tx, ty = face[2] - fw * 0.2, face[1] + fh * 0.2   # 이마 위 앞머리의 오른쪽 윗부분
    for pin in pins:
        l, t, r, b = pin["bbox"]
        dx, dy = round(tx - (l + r) / 2), round(ty - (t + b) / 2)
        nl, nt = max(0, min(W - (r - l), l + dx)), max(0, min(H - (b - t), t + dy))
        pin["bbox"] = [nl, nt, nl + (r - l), nt + (b - t)]
        pin["moved"] = [nl - l, nt - t]
        layers.remove(pin)
        layers.insert(layers.index(fronts[-1]) + 1, pin)   # 앞머리 바로 위
    return len(pins)


def find_original(psd_path):
    """See-through 결과 PSD면, AI에 넣었던 원본 그림을 자동으로 찾는다 (input 폴더의 같은 이름)."""
    for folder in (psd_path.parent, psd_path.parent.parent / "input", psd_path.parent.parent.parent / "input"):
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            p = folder / (psd_path.stem + ext)
            if p.is_file():
                return p
    return None


def extract(psd_path, name=None, scale=None, original=None, mouth_open=None, eyes_closed=None, mouth_half=None,
            mouths=None, pin_bangs=False):
    """mouths: 모음 입 모양 그림 {"i": 경로, "u": ..., "e": ..., "o": ...} ('아'는 mouth_open)"""
    try:
        from psd_tools import PSDImage
    except ImportError:
        sys.exit("psd-tools가 없어요. 먼저: pip install -r requirements.txt")

    psd_path = Path(psd_path)
    if not psd_path.exists():
        sys.exit(f"PSD 파일을 못 찾았어요: {psd_path}")
    psd = PSDImage.open(psd_path)
    W, H = psd.size
    if scale is None:
        scale = min(1.0, MAX_SIDE / max(W, H))
    name = safe_name(name or psd_path.stem)
    out = MODELS / name
    (out / "layers").mkdir(parents=True, exist_ok=True)
    for old in (out / "layers").glob("*.png"):
        old.unlink()

    # 예전에 손으로 고친 역할이 있으면 그대로 살림
    manual = {}
    old_json = out / "model.json"
    if old_json.exists():
        try:
            for ly in json.loads(old_json.read_text(encoding="utf-8"))["layers"]:
                if ly.get("manual"):
                    manual[(ly["name"], tuple(ly["folders"]))] = ly
        except (ValueError, KeyError):
            pass

    layers, warnings = [], []

    def walk(group, folders, parent_visible):
        for layer in group:  # 아래(뒤) 레이어부터 위(앞) 레이어 순서
            visible = parent_visible and layer.visible
            if layer.is_group():
                walk(layer, folders + [fix_name(layer.name)], visible)
                continue
            if getattr(layer, "clipping", False):
                continue  # 클리핑 레이어(그림자 등)는 아래 레이어에 합쳐서 꺼냄
            if layer.kind not in ("pixel", "type", "shape", "smartobject"):
                continue  # 조정 레이어 등은 건너뜀
            me = layer
            img = layer.composite(layer_filter=lambda l: l is me or l.visible)
            if img is None:
                continue
            img = img.convert("RGBA")
            # AI가 나눈 PSD는 거의 투명한 점이 그림 전체에 흩어져 있기도 함 → 지우고 실제 그림 범위만 잡기
            alpha = img.getchannel("A").point(lambda a: 0 if a < ALPHA_NOISE else a)
            img.putalpha(alpha)
            crop = alpha.getbbox()
            if crop is None:
                continue  # 완전히 투명한 레이어
            img = img.crop(crop)
            left, top = layer.left + crop[0], layer.top + crop[1]
            right, bottom = left + img.width, top + img.height
            if scale != 1.0:
                w2, h2 = max(1, round(img.width * scale)), max(1, round(img.height * scale))
                img = img.resize((w2, h2))
                left, top = left * scale, top * scale
                right, bottom = left + w2, top + h2
            blend = str(getattr(layer.blend_mode, "name", layer.blend_mode)).lower()
            if blend not in SUPPORTED_BLEND:
                warnings.append(f"'{layer.name}': 합성 모드 {blend} → 보통(normal)으로 표시")
                blend = "normal"
            if blend == "pass_through":
                blend = "normal"
            idx = len(layers)
            fname = f"{idx:03d}.png"
            img.save(out / "layers" / fname)
            layers.append({
                "id": idx, "name": fix_name(layer.name), "folders": folders, "file": fname,
                "bbox": [round(left, 1), round(top, 1), round(right, 1), round(bottom, 1)],
                "visible": bool(visible), "blend": blend,
            })

    walk(psd, [], True)
    if not layers:
        sys.exit("그림이 든 레이어를 하나도 못 찾았어요. 레이어가 나뉜 PSD인지 확인해 주세요.")

    anchors = auto_rig(layers, W * scale, H * scale)
    for ly in layers:
        old = manual.get((ly["name"], tuple(ly["folders"])))
        if old:
            for k in ("role", "side", "depth", "sway", "visible", "manual"):
                if k in old:
                    ly[k] = old[k]
    # ── 안 움직이는 몸 부분 합치기 (경계선 없애기) ──
    MW, MH = round(W * scale), round(H * scale)
    n = merge_static_body(layers, out, MW, MH)
    if n:
        print(f"🧩 따로 안 움직이는 몸 레이어 {n}장을 한 장으로 합침 (경계선 없애기)")

    # ── 원본 그림이 있으면: 보이는 부분 색 되살리기 + 고쳐 그린 입/눈 넣기 ──
    if original == "none":
        original = None  # 원본 색 되살리기 끄기 (비교용)
    else:
        original = Path(original) if original else find_original(psd_path)
    orig = None
    if original and original.is_file():
        orig, why = load_original(original, MW, MH)
        if why:
            warnings.append(why)
        else:
            restore_original(layers, out, orig, MW, MH)
            glow = capture_glow(layers, out, orig, MW, MH)
            print(f"🎨 원본 그림 색으로 되살림: {original.name} (눈 · 입 · 장식 · 몸의 보이는 부분"
                  + (", 장식 빛" if glow else "") + ")")
    elif original:
        warnings.append(f"원본 그림을 못 찾았어요: {original}")
    clean_under_mouth(layers, out)
    if pin_bangs and pin_on_bangs(layers, out, MW, MH):
        print("📌 머리 장식을 앞머리 오른쪽 위로 옮겨 붙임")
    # 순서: 벌린 입 → 조금 벌린 입(다문 입 바로 위에 들어감) → 감은 눈
    vowel_parts = [(f"mouth_{v}", p) for v, p in (mouths or {}).items()]
    for kind, part in [("mouth_open", mouth_open)] + vowel_parts + [("mouth_half", mouth_half), ("eye_closed", eyes_closed)]:
        if not part:
            continue
        if orig is None:
            sys.exit("입/눈 그림을 넣으려면 원본 그림이 필요해요: --original 원본.png")
        try:
            added = import_part(layers, out, orig, _align_part(part, original), kind, MW, MH)
            print(f"🖌 그림에서 오려 넣음: {', '.join(added)}")
        except ValueError as e:
            sys.exit(f"❌ {e}")
    made = synth_mouth_open(layers, out)
    if made:
        warnings.append("벌린 입 레이어가 없어서 자동으로 그려 넣었어요 ('입 벌림 (자동)'). 직접 그린 게 있으면 그게 더 자연스러워요.")

    model = {
        "name": name, "source": psd_path.name, "width": round(W * scale), "height": round(H * scale),
        "scale": scale, "anchors": anchors, "layers": layers,
    }
    old_json.write_text(json.dumps(model, ensure_ascii=False, indent=1), encoding="utf-8")

    # 결과 요약
    counts = {}
    for ly in layers:
        counts[ly["role"]] = counts.get(ly["role"], 0) + 1
    print(f"\n✅ '{name}' 변환 완료: 레이어 {len(layers)}개, 크기 {model['width']}×{model['height']} (배율 {scale:.2f})")
    for role, n in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"   {ROLE_LABELS.get(role, role):<14} {n}개")
    if counts.get("other"):
        print("   ⚠ '기타'로 분류된 레이어는 화면 오른쪽 목록에서 역할을 골라 주세요.")
    for w in warnings[:10]:
        print("   ⚠", w)
    return name


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(HERE), **kw)

    def log_message(self, *a):
        pass  # 화면을 조용하게

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", ""):
            self.send_response(302)
            self.send_header("Location", "/viewer/")
            self.end_headers()
            return
        if url.path == "/api/models":
            names = sorted(p.parent.name for p in MODELS.glob("*/model.json"))
            return self._json(200, names)
        if url.path == "/api/rules":
            return self._json(200, {"labels": ROLE_LABELS, "depth": DEPTH, "sway": SWAY,
                                    "head_roles": sorted(HEAD_ROLES)})
        if url.path == "/api/events":
            return self._events()
        if url.path.startswith("/api/audio/"):
            token = url.path.rsplit("/", 1)[-1].split(".")[0]
            p = AUDIO.get(token)
            if not p or not p.is_file():
                return self._json(404, {"error": "소리 파일이 없어요"})
            body = p.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(p.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def _events(self):
        """화면이 계속 연결해 두고 두뇌의 명령을 받는 통로 (Server-Sent Events)."""
        q = queue.Queue()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.end_headers()
        with LISTENERS_LOCK:
            LISTENERS.add(q)
        try:
            while True:
                try:
                    ev = q.get(timeout=15)
                    data = "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
                except queue.Empty:
                    data = ": ping\n\n"  # 연결 유지용
                self.wfile.write(data.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionError, OSError):
            pass
        finally:
            with LISTENERS_LOCK:
                LISTENERS.discard(q)

    def do_POST(self):
        url = urlparse(self.path)
        if url.path == "/api/avatar":
            try:
                length = int(self.headers.get("Content-Length", 0))
                ev = make_event(json.loads(self.rfile.read(length).decode("utf-8")))
            except (ValueError, TypeError) as e:
                return self._json(400, {"error": str(e)})
            return self._json(200, {"ok": True, "screens": broadcast(ev)})
        if url.path != "/api/save":
            return self._json(404, {"error": "not found"})
        name = safe_name(parse_qs(url.query).get("model", [""])[0])
        target = MODELS / name / "model.json"
        if not target.exists():
            return self._json(404, {"error": "모델이 없어요"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            assert isinstance(data, dict) and isinstance(data.get("layers"), list)
        except (ValueError, AssertionError):
            return self._json(400, {"error": "잘못된 데이터"})
        target.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        self._json(200, {"ok": True})

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(model=None, open_browser=True):
    ThreadingHTTPServer.request_queue_size = 128  # 레이어 그림 수십 장을 한꺼번에 받아도 거절하지 않게
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True  # 화면 연결이 열려 있어도 Ctrl+C로 바로 끝나게
    url = f"http://127.0.0.1:{PORT}/viewer/" + (f"?model={quote(model)}" if model else "")
    print(f"\n🌐 화면 주소: {url}")
    if model:
        print(f"📺 OBS 브라우저 소스 주소: {url}&obs=1")
    print("   끝내려면 이 창에서 Ctrl+C")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n종료했어요.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="PSD 자동 리깅 도구")
    p.add_argument("psd", nargs="?", help="변환할 PSD 파일 (없으면 화면만 열기)")
    p.add_argument("--name", help="모델 이름 (기본: PSD 파일 이름)")
    p.add_argument("--scale", type=float, help="크기 배율 (예: 0.5)")
    p.add_argument("--original", help="AI로 나누기 전 원본 그림 (보이는 부분 색을 원본대로 되살림, See-through 결과면 자동으로 찾음)")
    p.add_argument("--mouth-open", help="원본에서 입만 벌리게 고쳐 그린 그림 (PixAI 등)")
    p.add_argument("--mouth-half", help="원본에서 입만 조금 벌리게 고쳐 그린 그림 (립싱크 중간 단계, 있으면 더 자연스러움)")
    for v, k in (("i", "이"), ("u", "우"), ("e", "에"), ("o", "오")):
        p.add_argument(f"--mouth-{v}", help=f"'{k}' 하는 입 모양으로 고쳐 그린 그림 (말하는 글자에 맞춰 입 모양이 바뀜)")
    p.add_argument("--eyes-closed", help="원본에서 눈만 감게 고쳐 그린 그림 (PixAI 등)")
    p.add_argument("--pin-on-bangs", action="store_true", help="머리 장식을 따로 빼서 앞머리 오른쪽 위에 붙이기")
    p.add_argument("--no-open", action="store_true", help="브라우저를 자동으로 열지 않기")
    p.add_argument("--no-serve", action="store_true", help="변환만 하고 화면은 안 열기")
    args = p.parse_args()

    mouths = {v: getattr(args, f"mouth_{v}") for v in "iueo" if getattr(args, f"mouth_{v}")}
    model = extract(args.psd, args.name, args.scale, args.original, args.mouth_open, args.eyes_closed,
                    args.mouth_half, mouths, args.pin_on_bangs) \
        if args.psd else None
    if not args.no_serve:
        serve(model, not args.no_open)


if __name__ == "__main__":
    main()
