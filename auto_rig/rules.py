"""자동 리깅 규칙: 레이어 이름 → 역할(role), 왼/오른쪽, 깊이.

레이어 이름(그리고 그 레이어가 들어 있는 폴더 이름)에 아래 단어가 들어 있으면
그 역할로 정한다. 한국어 · 영어 · 일본어 이름을 모두 알아듣는다.
위에 있는 규칙일수록 먼저 검사한다 (예: '눈썹'은 '눈'보다 먼저).
"""

import re

# (역할, 찾을 단어들) — 순서가 중요함
ROLE_RULES = [
    # See-through(그림 → PSD 자동 분리 AI)가 붙이는 이름. '~wear'는 'ear'(귀)로 잘못 걸리지 않게 맨 먼저
    ("accessory", ["headwear", "earwear", "eyewear", "neckwear", "wings"]),
    ("body", ["topwear", "legwear", "footwear", "objects"]),
    ("skirt", ["bottomwear", "tail"]),
    ("arm", ["handwear"]),
    ("iris", ["irides"]),
    ("background", ["배경", "background", "bg", "背景"]),
    ("eye_closed", ["감은눈", "눈감", "closed eye", "eye closed", "eyeclosed", "閉じ目", "閉眼"]),
    ("lash", ["속눈썹", "눈꺼풀", "윗눈", "lash", "lid", "まつ毛", "睫毛", "まぶた", "上瞼"]),
    ("brow", ["눈썹", "brow", "眉"]),
    ("iris", ["눈동자", "동공", "홍채", "하이라이트", "iris", "pupil", "highlight", "瞳", "ハイライト"]),
    ("eye_white", ["흰자", "눈흰", "eye white", "eyewhite", "sclera", "白目"]),
    # 흰자·눈동자·속눈썹이 한 장으로 합쳐진 '눈' 레이어
    ("eye", ["눈", "eye", "目"]),
    # 조금 벌린 입 (립싱크 중간 단계) — '벌림'보다 먼저 확인
    ("mouth_half", ["조금벌", "반쯤벌", "살짝벌", "입반", "mouth half", "mouthhalf", "half open", "口半"]),
    # 모음 입 모양 (아는 벌린 입) — 이름 예: '입 이', '입 우', '입 에', '입 오'
    ("mouth_i", ["입이", "입모양이", "口い"]),
    ("mouth_u", ["입우", "입모양우", "口う"]),
    ("mouth_e", ["입에", "입모양에", "口え"]),
    ("mouth_o", ["입오", "입모양오", "口お"]),
    ("mouth_open", ["입벌", "벌린입", "입열", "열린입", "벌림", "mouth open", "mouthopen", "open mouth", "口開"]),
    ("mouth_inner", ["입안", "혀", "치아", "이빨", "mouth inner", "tongue", "teeth", "口内", "舌", "歯"]),
    ("mouth", ["입", "mouth", "lip", "口"]),
    ("nose", ["코", "nose", "鼻"]),
    ("blush", ["볼터치", "홍조", "blush", "cheek", "頬", "チーク"]),
    ("front_hair", ["앞머리", "front hair", "fronthair", "bangs", "前髪"]),
    ("side_hair", ["옆머리", "side hair", "sidehair", "横髪", "サイド"]),
    ("back_hair", ["뒷머리", "back hair", "backhair", "後ろ髪", "後髪"]),
    ("accessory", ["머리핀", "핀", "장식", "리본", "고리", "accessory", "hairpin", "ribbon", "ring", "髪飾り", "飾り"]),
    ("ear", ["귀", "ear", "耳"]),
    ("face", ["얼굴", "피부", "face", "skin", "顔", "輪郭"]),
    ("neck", ["목", "neck", "首"]),
    ("arm", ["팔", "손", "arm", "hand", "腕", "手"]),
    ("skirt", ["치마", "스커트", "드레스아래", "자락", "skirt", "hem", "スカート", "裾"]),
    ("body", ["몸", "몸통", "옷", "드레스", "가슴", "어깨", "body", "torso", "cloth", "dress", "shirt", "体", "胴", "服"]),
    # 폴더 이름이 그냥 '머리'/'hair'인 경우는 맨 마지막에 (뒷머리로 취급)
    ("back_hair", ["머리", "hair", "髪"]),
]

# 머리(고개)와 함께 움직이는 역할
HEAD_ROLES = {
    "face", "eye", "eye_white", "iris", "lash", "eye_closed", "brow", "mouth", "mouth_open",
    "mouth_half", "mouth_i", "mouth_u", "mouth_e", "mouth_o", "mouth_inner", "nose", "blush", "front_hair", "side_hair", "back_hair", "accessory", "ear",
}

# 깊이: 고개를 돌릴 때 얼마나 많이 밀리는지 (+는 앞쪽, -는 뒤쪽)
DEPTH = {
    "background": 0.0, "back_hair": -0.7, "body": 0.0, "arm": 0.05, "skirt": 0.0, "neck": -0.1,
    "ear": -0.2, "face": 0.35, "blush": 0.55, "eye": 0.62, "eye_white": 0.6, "iris": 0.62, "lash": 0.65,
    "eye_closed": 0.65, "brow": 0.75, "nose": 0.9, "mouth": 0.6, "mouth_open": 0.6, "mouth_half": 0.6,
    "mouth_i": 0.6, "mouth_u": 0.6, "mouth_e": 0.6, "mouth_o": 0.6,
    "mouth_inner": 0.58, "side_hair": 0.3, "front_hair": 1.0, "accessory": 0.8, "other": 0.3,
}

# 바람/관성에 흔들리는 정도 (0 = 안 흔들림)
SWAY = {"front_hair": 0.35, "side_hair": 0.8, "back_hair": 1.0, "skirt": 0.45, "accessory": 0.15}

ROLE_LABELS = {
    "background": "배경 (안 움직임)", "face": "얼굴", "eye": "눈 (통째로 한 장)", "eye_white": "눈 흰자", "iris": "눈동자",
    "lash": "속눈썹·눈꺼풀", "eye_closed": "감은 눈", "brow": "눈썹", "mouth": "입 (다문)",
    "mouth_half": "입 (조금 벌린)", "mouth_open": "입 (벌린 · 아)",
    "mouth_i": "입 (이)", "mouth_u": "입 (우)", "mouth_e": "입 (에)", "mouth_o": "입 (오)", "mouth_inner": "입 안", "nose": "코", "blush": "볼터치",
    "front_hair": "앞머리", "side_hair": "옆머리", "back_hair": "뒷머리", "accessory": "머리 장식",
    "ear": "귀", "neck": "목", "body": "몸·옷", "arm": "팔·손", "skirt": "치마·옷자락",
    "other": "기타 (머리와 함께)",
}

_LEFT = ["왼", "좌", "left", "_l", " l", "-l", "(l)", ".l", "左"]
_RIGHT = ["오른", "우측", "right", "_r", " r", "-r", "(r)", ".r", "右"]


def _norm(text):
    return re.sub(r"\s+", " ", text.lower()).strip()


def guess_role(name, folders):
    """레이어 이름을 먼저 보고, 못 정하면 폴더 이름을 안쪽부터 본다."""
    for text in [name] + list(reversed(folders)):
        t = _norm(text).replace(" ", "").replace("_", "")
        for role, words in ROLE_RULES:
            if any(w.replace(" ", "") in t for w in words):
                return role
    return "other"


def guess_side(name, folders):
    """이름에 왼/오른이 적혀 있으면 그걸 쓰고, 없으면 None (나중에 위치로 정함)."""
    for text in [name] + list(reversed(folders)):
        t = " " + _norm(text) + " "
        if any(w in t for w in _LEFT):
            return "L"
        if any(w in t for w in _RIGHT):
            return "R"
    return None


def auto_rig(layers, canvas_w, canvas_h):
    """layers: [{name, folders, bbox:[l,t,r,b]}...] → 역할 · 쪽 · 깊이 · 흔들림을 채워 넣고,
    머리 중심/목 위치 같은 기준점을 계산해서 돌려준다."""
    for ly in layers:
        ly["role"] = guess_role(ly["name"], ly["folders"])
        ly["side"] = guess_side(ly["name"], ly["folders"])

    def union(roles):
        boxes = [ly["bbox"] for ly in layers if ly["role"] in roles]
        if not boxes:
            return None
        return [min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes)]

    face = union({"face"}) or union({"eye_white", "iris", "mouth", "nose"}) \
        or [canvas_w * 0.35, canvas_h * 0.1, canvas_w * 0.65, canvas_h * 0.35]
    cx = (face[0] + face[2]) / 2
    cy = (face[1] + face[3]) / 2
    radius = max(face[2] - face[0], face[3] - face[1]) / 2
    body = union({"body", "neck"})

    # 왼/오른쪽이 이름에 없으면 얼굴 중심 기준 위치로 정함 (화면에서 왼쪽 = 'L')
    for ly in layers:
        if ly["side"] is None and ly["role"] in {"eye", "eye_white", "iris", "lash", "eye_closed", "brow", "side_hair", "ear", "arm"}:
            mid = (ly["bbox"][0] + ly["bbox"][2]) / 2
            ly["side"] = "L" if mid < cx else "R"
        ly["depth"] = DEPTH.get(ly["role"], 0.3)
        ly["sway"] = SWAY.get(ly["role"], 0.0)

    return {
        "head_center": [cx, cy],
        "head_radius": radius,
        "neck": [cx, face[3]],          # 고개가 기우는 중심 = 턱 아래
        "body_bottom": [cx, body[3] if body else canvas_h],
    }
