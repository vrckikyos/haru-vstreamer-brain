"""테스트용 PSD 만들기 — 레이어가 나뉜 간단한 캐릭터 (하루 색감).

    python make_test_psd.py   →  samples/테스트캐릭터.psd

진짜 하루 PSD가 생기기 전에 자동 리깅이 잘 되는지 확인하는 용도.
"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from psd_tools import PSDImage
from psd_tools.api.layers import Group, PixelLayer

W, H = 1000, 1400
SS = 2  # 2배로 그린 뒤 줄여서 테두리를 부드럽게

SKIN = (255, 236, 226, 255)
SKIN_SHADE = (240, 206, 196, 255)
LINE = (70, 60, 90, 255)
WHITE = (255, 255, 255, 255)


def canvas():
    return Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))


def s(*v):
    return [x * SS for x in v]


def finish(img):
    return img.resize((W, H), Image.LANCZOS)


def gradient_fill(mask, top_color, bottom_color, y0, y1):
    """mask(알파) 모양에 위→아래 그라데이션 색을 입힘."""
    w, h = mask.size
    t = np.clip((np.arange(h) - y0) / max(1, (y1 - y0)), 0, 1)[:, None]
    rgb = np.array(top_color[:3]) * (1 - t) + np.array(bottom_color[:3]) * t  # (h, 3)
    arr = np.zeros((h, w, 4), np.uint8)
    arr[..., :3] = rgb[:, None, :].round().astype(np.uint8)
    arr[..., 3] = 255
    grad = Image.fromarray(arr, "RGBA")
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(grad, (0, 0), mask)
    return out


def hair_mask(polys):
    m = Image.new("L", (W * SS, H * SS), 0)
    d = ImageDraw.Draw(m)
    for p in polys:
        d.polygon([(x * SS, y * SS) for x, y in p], fill=255)
    return m


SILVER = (226, 230, 240)
BLUE = (90, 150, 230)


def layer_back_hair():
    m = hair_mask([[(300, 230), (500, 130), (700, 230), (760, 600), (740, 900), (640, 960),
                    (500, 900), (360, 960), (260, 900), (240, 600)]])
    return finish(gradient_fill(m, SILVER, BLUE, 400 * SS, 950 * SS))


def layer_body():
    img = canvas()
    d = ImageDraw.Draw(img)
    # 드레스: 어깨가 드러난 흰색→파란색
    m = hair_mask([[(330, 700), (670, 700), (720, 1000), (800, 1400), (200, 1400), (280, 1000)]])
    dress = gradient_fill(m, (255, 255, 255), (110, 160, 235), 700 * SS, 1400 * SS)
    # 어깨·팔 피부
    d.ellipse(s(250, 640, 420, 780), fill=SKIN)
    d.ellipse(s(580, 640, 750, 780), fill=SKIN)
    d.rectangle(s(330, 650, 670, 720), fill=SKIN)
    img.alpha_composite(dress)
    d = ImageDraw.Draw(img)
    d.line(s(330, 700, 670, 700), fill=(190, 195, 210, 255), width=6 * SS)  # 은색 테두리
    return finish(img)


def layer_neck():
    img = canvas()
    d = ImageDraw.Draw(img)
    d.rectangle(s(455, 520, 545, 680), fill=SKIN_SHADE)
    return finish(img)


def layer_face():
    img = canvas()
    d = ImageDraw.Draw(img)
    d.ellipse(s(330, 230, 670, 600), fill=SKIN)
    d.polygon([(x * SS, y * SS) for x, y in [(350, 420), (650, 420), (560, 590), (500, 615), (440, 590)]], fill=SKIN)
    return finish(img)


def eye_white(cx):
    img = canvas()
    ImageDraw.Draw(img).ellipse(s(cx - 52, 395, cx + 52, 470), fill=WHITE)
    return finish(img)


def iris(cx):
    img = canvas()
    d = ImageDraw.Draw(img)
    d.ellipse(s(cx - 30, 392, cx + 30, 472), fill=(70, 130, 220, 255))
    d.ellipse(s(cx - 16, 412, cx + 16, 452), fill=(30, 60, 140, 255))
    # 왼쪽 위 작은 별 하이라이트
    sx, sy, r = cx - 14, 410, 8
    star = [(sx, sy - r), (sx + 2.5, sy - 2.5), (sx + r, sy), (sx + 2.5, sy + 2.5),
            (sx, sy + r), (sx - 2.5, sy + 2.5), (sx - r, sy), (sx - 2.5, sy - 2.5)]
    d.polygon([(x * SS, y * SS) for x, y in star], fill=WHITE)
    return finish(img)


def lash(cx):
    img = canvas()
    d = ImageDraw.Draw(img)
    d.arc(s(cx - 58, 385, cx + 58, 480), 195, 345, fill=LINE, width=9 * SS)
    return finish(img)


def eye_closed(cx):
    img = canvas()
    ImageDraw.Draw(img).arc(s(cx - 52, 400, cx + 52, 460), 20, 160, fill=LINE, width=7 * SS)
    return finish(img)


def brow(cx):
    img = canvas()
    ImageDraw.Draw(img).arc(s(cx - 50, 345, cx + 50, 400), 200, 340, fill=(150, 150, 175, 255), width=6 * SS)
    return finish(img)


def nose():
    img = canvas()
    ImageDraw.Draw(img).line(s(500, 500, 494, 518), fill=SKIN_SHADE, width=4 * SS)
    return finish(img)


def mouth():
    img = canvas()
    ImageDraw.Draw(img).arc(s(470, 528, 530, 560), 20, 160, fill=(190, 90, 100, 255), width=5 * SS)
    return finish(img)


def mouth_open():
    img = canvas()
    d = ImageDraw.Draw(img)
    d.ellipse(s(474, 535, 526, 580), fill=(150, 50, 70, 255))
    d.ellipse(s(484, 560, 516, 580), fill=(230, 120, 130, 255))
    return finish(img)


def blush():
    img = canvas()
    d = ImageDraw.Draw(img)
    d.ellipse(s(365, 480, 425, 510), fill=(255, 170, 170, 110))
    d.ellipse(s(575, 480, 635, 510), fill=(255, 170, 170, 110))
    return finish(img.filter(ImageFilter.GaussianBlur(6 * SS)))


def side_hair(left):
    if left:
        poly = [(330, 300), (370, 300), (390, 600), (360, 820), (300, 860), (320, 620)]
    else:
        poly = [(670, 300), (630, 300), (610, 600), (640, 820), (700, 860), (680, 620)]
    return finish(gradient_fill(hair_mask([poly]), SILVER, BLUE, 450 * SS, 860 * SS))


def front_hair():
    polys = [
        [(310, 330), (360, 200), (500, 150), (640, 200), (690, 330), (690, 400), (650, 330),
         (610, 385), (570, 320), (530, 390), (500, 320), (460, 390), (420, 320), (380, 385),
         (345, 330), (310, 400)],
    ]
    return finish(gradient_fill(hair_mask(polys), (240, 242, 248), (200, 215, 240), 150 * SS, 400 * SS))


def hairpin():
    img = canvas()
    d = ImageDraw.Draw(img)
    d.ellipse(s(615, 255, 675, 315), outline=(255, 255, 255, 255), width=8 * SS)
    glow = img.filter(ImageFilter.GaussianBlur(5 * SS))
    glow.alpha_composite(img)
    return finish(glow)


def main():
    out = Path(__file__).resolve().parent / "samples"
    out.mkdir(exist_ok=True)
    psd = PSDImage.new("RGB", (W, H))

    def add(parent, name, img, visible=True):
        layer = PixelLayer.frompil(img, parent, name)
        layer.name = name  # 한 번 더 넣어야 유니코드 이름 칸이 생김
        layer.visible = visible
        return layer

    add(psd, "뒷머리", layer_back_hair())
    add(psd, "목", layer_neck())
    add(psd, "몸 (드레스)", layer_body())

    head = Group.new(psd, "머리")
    add(head, "얼굴", layer_face())
    add(head, "볼터치", blush())
    for side, cx in (("L", 430), ("R", 570)):
        add(head, f"눈 흰자 {side}", eye_white(cx))
        add(head, f"눈동자 {side}", iris(cx))
        add(head, f"속눈썹 {side}", lash(cx))
        add(head, f"감은눈 {side}", eye_closed(cx), visible=False)
        add(head, f"눈썹 {side}", brow(cx))
    add(head, "코", nose())
    add(head, "입", mouth())
    add(head, "입 벌림", mouth_open(), visible=False)
    add(head, "옆머리 왼쪽", side_hair(True))
    add(head, "옆머리 오른쪽", side_hair(False))
    add(head, "앞머리", front_hair())
    add(head, "머리핀 (고리)", hairpin())

    path = out / "테스트캐릭터.psd"
    # 옛날 방식 이름 칸은 한글을 못 담아서 utf-8로 저장 (포토샵은 별도의 유니코드 이름 칸을 읽음)
    psd.save(path, encoding="utf-8")
    print("만들었어요:", path)


if __name__ == "__main__":
    main()
