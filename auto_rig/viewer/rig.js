// 하루 자동 리깅 — 화면(뷰어)
// PSD에서 꺼낸 레이어마다 그물(메시)을 씌우고, 역할에 맞게 그물 점을 움직여서
// 고개 돌리기 · 눈 깜빡임 · 입 움직임 · 머리카락 흔들림을 만든다. (WebGL)
"use strict";

// ───────────── 조절값 (Live2D의 '파라미터'와 같은 개념) ─────────────
const PARAMS = {
  angleX:     { min: -30, max: 30, def: 0, label: "고개 좌우" },
  angleY:     { min: -30, max: 30, def: 0, label: "고개 위아래" },
  angleZ:     { min: -30, max: 30, def: 0, label: "고개 기울기" },
  eyeLOpen:   { min: 0, max: 1, def: 1, label: "왼눈 뜨기" },
  eyeROpen:   { min: 0, max: 1, def: 1, label: "오른눈 뜨기" },
  eyeBallX:   { min: -1, max: 1, def: 0, label: "눈동자 좌우" },
  eyeBallY:   { min: -1, max: 1, def: 0, label: "눈동자 위아래" },
  browY:      { min: -1, max: 1, def: 0, label: "눈썹 위아래" },
  mouthOpen:  { min: 0, max: 1, def: 0, label: "입 벌리기" },
  smile:      { min: -1, max: 1, def: 0, label: "입꼬리 (웃음)" },
  blush:      { min: 0, max: 1, def: 0, label: "볼 빨개짐" },
  bodyAngleX: { min: -10, max: 10, def: 0, label: "몸 좌우" },
  bodyAngleZ: { min: -10, max: 10, def: 0, label: "몸 기울기" },
  breath:     { min: 0, max: 1, def: 0, label: "숨쉬기" },
};
const P = {};          // 지금 값
const manual = {};     // 손으로 움직인 조절값 (자동 움직임이 덮어쓰지 않음)
for (const k in PARAMS) P[k] = PARAMS[k].def;

// 입 모양 (전문 VTuber 모델의 '아 · 이 · 우 · 에 · 오' 립싱크)
const VOWEL_OF = { mouth_open: "a", mouth_i: "i", mouth_u: "u", mouth_e: "e", mouth_o: "o" };
const VOWEL_OPEN = { a: 1, i: 0.55, u: 0.5, e: 0.75, o: 0.8 };      // 모음마다 입을 벌리는 정도
const VOWEL_FALLBACK = { a: "a", i: "ie", u: "uo", e: "ei", o: "ou" };  // 그림이 없으면 비슷한 모양으로
const vowelW = { a: 1, i: 0, u: 0, e: 0, o: 0 };   // 지금 섞여 보이는 정도
let vowelNow = "a";
let talkLine = null;   // 두뇌가 보낸 문장으로 만든 입 모양 순서 [{start, end, v, open, close}]

// 한글 모음 → 입 모양 (ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ)
const JUNG = ["a", "e", "a", "e", "a", "e", "a", "e", "o", "a", "e", "e", "o", "u", "o", "e", "i", "u", "i", "i", "i"];
const JUNG_OPEN = [1, 0.8, 1, 0.8, 0.75, 0.75, 0.75, 0.75, 0.8, 1, 0.8, 0.75, 0.8, 0.5, 0.8, 0.75, 0.55, 0.5, 0.35, 0.45, 0.55];
const LIP_CLOSE = new Set([6, 7, 8, 17]);   // ㅁ ㅂ ㅃ ㅍ 로 시작하면 입술이 먼저 닫힘

function buildTalkLine(text, seconds, now) {
  const units = [];
  for (const ch of Array.from(text)) {
    const c = ch.charCodeAt(0);
    if (c >= 0xac00 && c <= 0xd7a3) {
      const k = c - 0xac00, cho = Math.floor(k / 588), jung = Math.floor((k % 588) / 28);
      units.push({ v: JUNG[jung], open: JUNG_OPEN[jung], close: LIP_CLOSE.has(cho), w: 1 });
    } else if (/[aeiouAEIOU]/.test(ch)) {
      const v = ch.toLowerCase();
      units.push({ v, open: VOWEL_OPEN[v], close: false, w: 0.7 });
    } else if (/[0-9A-Za-z]/.test(ch)) {
      units.push({ v: "e", open: 0.4, close: /[bmpBMP]/.test(ch), w: 0.4 });
    } else if (/\s/.test(ch)) {
      units.push({ v: null, open: 0, w: 0.5 });
    } else if (/[.,!?~…]/.test(ch)) {
      units.push({ v: null, open: 0, w: 1.2 });
    }
  }
  const total = units.reduce((s, u) => s + u.w, 0);
  if (!total || !seconds) return null;
  let t = now;
  return units.map(u => { const d = seconds * u.w / total; const it = Object.assign({ start: t, end: t + d }, u); t += d; return it; });
}

// 소리(목소리 · 마이크)의 높고 낮은 소리 비율로 모음을 어림 (아 · 이 · 우 · 에 · 오)
let specData = null;
function guessVowel(an) {
  if (!specData || specData.length !== an.frequencyBinCount) specData = new Float32Array(an.frequencyBinCount);
  an.getFloatFrequencyData(specData);
  const hz = an.context.sampleRate / an.fftSize;
  const band = (a, b) => { let s = 0; for (let i = Math.floor(a / hz); i < Math.min(specData.length, b / hz); i++) s += Math.pow(10, specData[i] / 10); return s; };
  const e1 = band(250, 700), e2 = band(700, 1200), e3 = band(1200, 2000), e4 = band(2000, 3500);
  const hi = (e3 + e4) / (e1 + e2 + 1e-12), lo = e1 / (e1 + e2 + 1e-12);
  if (hi > 0.6) return lo > 0.55 ? "i" : "e";
  if (hi < 0.25) return lo > 0.6 ? "u" : "o";
  return "a";
}

function pickVowel(v) {
  for (const c of VOWEL_FALLBACK[v] || "a") if (rig.vowels.has(c)) return c;
  return rig.vowels.has("a") ? "a" : [...rig.vowels][0];
}

// 고개 돌리기 세기 (얼굴 반지름 R에 대한 비율, 고개를 끝까지 돌렸을 때)
const HEAD_SHIFT = 0.06;  // 머리 전체가 함께 밀리는 양
const HEAD_BULGE = 0.14;  // 얼굴 가운데(볼록한 앞쪽)가 더 밀리는 양 — 가장자리 · 귀 · 옆머리는 0
// 큰 틀 위에서 부위별로 조금 더 움직이는 양 (가운데에서만, 가장자리로 갈수록 0)
const HEAD_EXTRA = {
  nose: 0.07, brow: 0.045, front_hair: 0.06, eye: 0.03, eye_white: 0.03, iris: 0.035, lash: 0.03,
  eye_closed: 0.03, mouth: 0.03, mouth_open: 0.03, mouth_half: 0.03, mouth_inner: 0.03,
  mouth_i: 0.03, mouth_u: 0.03, mouth_e: 0.03, mouth_o: 0.03, blush: 0.02, accessory: 0.02,
};
const HIDDEN_ROLES = ["mouth_open", "mouth_half", "mouth_i", "mouth_u", "mouth_e", "mouth_o", "eye_closed", "mouth_inner"];  // 평소엔 숨어 있다가 조절값으로 나타남
const EYE_PARTS = new Set(["eye", "eye_white", "iris", "lash", "eye_closed"]);
const HEADISH_FOLDER = /머리|얼굴|head|face|頭|顔/i;

let RULES = { labels: {}, depth: {}, sway: {}, head_roles: [] };
let HEAD_ROLES = new Set();
let model = null;      // model.json 내용
let layers = [];       // 그리기용 레이어 (model.layers + 텍스처 · 그물)
let rig = null;        // 역할에서 계산한 기준점들
let modelName = "";
const query = new URLSearchParams(location.search);
const OBS = query.get("obs") === "1";

// ───────────── WebGL 준비 ─────────────
const canvas = document.getElementById("gl");
const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, stencil: true, antialias: true });
const msg = document.getElementById("msg");

const VS = `
attribute vec2 aPos; attribute vec2 aUV;
uniform vec2 uView; uniform vec2 uOffset; uniform float uScale;
varying vec2 vUV;
void main() {
  vec2 p = aPos * uScale + uOffset;
  gl_Position = vec4(p.x / uView.x * 2.0 - 1.0, 1.0 - p.y / uView.y * 2.0, 0.0, 1.0);
  vUV = aUV;
}`;
const FS = `
precision mediump float;
varying vec2 vUV; uniform sampler2D uTex; uniform float uAlpha; uniform float uCut; uniform vec3 uTint;
void main() {
  vec4 c = texture2D(uTex, vUV) * uAlpha;
  if (c.a < uCut) discard;
  c.rgb = mix(c.rgb, uTint * c.a, step(0.001, length(uTint)) * 0.6);
  gl_FragColor = c;
}`;

function shader(type, src) {
  const s = gl.createShader(type);
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
  return s;
}
const prog = gl.createProgram();
gl.attachShader(prog, shader(gl.VERTEX_SHADER, VS));
gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FS));
gl.linkProgram(prog);
gl.useProgram(prog);
const loc = {
  aPos: gl.getAttribLocation(prog, "aPos"), aUV: gl.getAttribLocation(prog, "aUV"),
  uView: gl.getUniformLocation(prog, "uView"), uOffset: gl.getUniformLocation(prog, "uOffset"),
  uScale: gl.getUniformLocation(prog, "uScale"), uTex: gl.getUniformLocation(prog, "uTex"),
  uAlpha: gl.getUniformLocation(prog, "uAlpha"), uCut: gl.getUniformLocation(prog, "uCut"),
  uTint: gl.getUniformLocation(prog, "uTint"),
};
gl.enable(gl.BLEND);
gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);

const BLEND = {
  normal: () => gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA),
  multiply: () => gl.blendFunc(gl.DST_COLOR, gl.ONE_MINUS_SRC_ALPHA),
  screen: () => gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_COLOR),
  linear_dodge: () => gl.blendFunc(gl.ONE, gl.ONE),
};

// ───────────── 모델 불러오기 ─────────────
let loadToken = 0;
function freeLayers(list) {
  for (const ly of list) { gl.deleteTexture(ly.tex); gl.deleteBuffer(ly.posBuf); gl.deleteBuffer(ly.uvBuf); gl.deleteBuffer(ly.idxBuf); }
}
async function loadModel(name) {
  // 모델을 빨리 연달아 바꾸면 두 모델의 그림이 섞이던 문제 → 마지막으로 고른 모델만 화면에 올림
  const token = ++loadToken;
  msg.textContent = "불러오는 중…";
  const m = await (await fetch(`../models/${encodeURIComponent(name)}/model.json`)).json();
  if (token !== loadToken) return;
  const fresh = await Promise.all(m.layers.map(info => makeLayer(info, name)));
  if (token !== loadToken) { freeLayers(fresh); return; }
  freeLayers(layers);   // 새 그림이 다 준비된 뒤에 옛 그림을 지움 (중간에 빈 화면 없음)
  model = m; modelName = name; layers = fresh;
  refreshVisibility();
  computeRig();
  resetView();
  msg.textContent = "";
  if (!OBS) buildLayerList();
  updateObsUrl();
}

function loadImage(src, tries = 4) {
  // 그림 수십 장을 한꺼번에 받다 보면 가끔 한 장이 실패함 → 잠깐 쉬었다가 다시 받기
  return new Promise((ok, fail) => {
    const im = new Image();
    im.onload = () => ok(im);
    im.onerror = () => tries > 1
      ? setTimeout(() => loadImage(src, tries - 1).then(ok, fail), 300)
      : fail(new Error("레이어 그림을 못 불러왔어요: " + src));
    im.src = src;
  });
}

async function makeLayer(info, name) {
  const img = await loadImage(`../models/${encodeURIComponent(name)}/layers/${info.file}`);
  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

  // 그물: 레이어 크기에 맞춰 가로세로 칸 수를 정함
  const [l, t, r, b] = info.bbox;
  const w = r - l, h = b - t;
  // 몸은 가슴이 부드럽게 휘도록 그물을 더 촘촘하게
  const cell = info.role === "body" ? 24 : 36, maxN = info.role === "body" ? 48 : 24;
  const cols = Math.max(2, Math.min(maxN, Math.round(w / cell)));
  const rows = Math.max(2, Math.min(maxN, Math.round(h / cell)));
  const n = (cols + 1) * (rows + 1);
  const rest = new Float32Array(n * 2), uv = new Float32Array(n * 2);
  for (let j = 0; j <= rows; j++) for (let i = 0; i <= cols; i++) {
    const k = (j * (cols + 1) + i) * 2;
    uv[k] = i / cols; uv[k + 1] = j / rows;
    rest[k] = l + w * i / cols; rest[k + 1] = t + h * j / rows;
  }
  const idx = new Uint16Array(cols * rows * 6);
  let p = 0;
  for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
    const a = j * (cols + 1) + i, c = a + cols + 1;
    idx.set([a, a + 1, c, a + 1, c + 1, c], p); p += 6;
  }
  const posBuf = gl.createBuffer(), uvBuf = gl.createBuffer(), idxBuf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, uvBuf); gl.bufferData(gl.ARRAY_BUFFER, uv, gl.STATIC_DRAW);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, idxBuf); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idx, gl.STATIC_DRAW);
  return Object.assign({}, info, {
    img, tex, posBuf, uvBuf, idxBuf, count: idx.length, rest, pos: new Float32Array(n * 2),
    w, h, cx: l + w / 2, cy: t + h / 2, flash: 0,
  });
}

// ───────────── 역할 → 기준점 계산 (자동 리깅의 핵심) ─────────────
function union(list) {
  if (!list.length) return null;
  return [Math.min(...list.map(x => x.bbox[0])), Math.min(...list.map(x => x.bbox[1])),
          Math.max(...list.map(x => x.bbox[2])), Math.max(...list.map(x => x.bbox[3]))];
}

// 레이어 그림의 투명도 (그림의 어느 점에 색이 칠해져 있는지 보려고)
function alphaAt(ly, x, y) {
  if (!ly.alpha) {
    const c = document.createElement("canvas");
    c.width = ly.img.width; c.height = ly.img.height;
    const g = c.getContext("2d", { willReadFrequently: true });
    g.drawImage(ly.img, 0, 0);
    ly.alpha = g.getImageData(0, 0, c.width, c.height).data;
  }
  const u = Math.floor((x - ly.bbox[0]) / ly.w * ly.img.width), v = Math.floor((y - ly.bbox[1]) / ly.h * ly.img.height);
  if (u < 0 || v < 0 || u >= ly.img.width || v >= ly.img.height) return 0;
  return ly.alpha[(v * ly.img.width + u) * 4 + 3];
}
// a의 칠해진 부분 중 b도 칠해져 있는 비율
function overlap(a, b) {
  let n = 0, hit = 0;
  for (let j = 0; j < 20; j++) for (let i = 0; i < 20; i++) {
    const x = a.bbox[0] + a.w * (i + 0.5) / 20, y = a.bbox[1] + a.h * (j + 0.5) / 20;
    if (alphaAt(a, x, y) < 128) continue;
    n++;
    if (alphaAt(b, x, y) >= 128) hit++;
  }
  return n ? hit / n : 0;
}

function computeRig() {
  const by = (pred) => layers.filter(pred);
  const faceBox = union(by(l => l.role === "face")) ||
    union(by(l => ["eye", "eye_white", "iris", "mouth", "nose"].includes(l.role))) ||
    [model.width * 0.35, model.height * 0.1, model.width * 0.65, model.height * 0.35];
  const C = [(faceBox[0] + faceBox[2]) / 2, (faceBox[1] + faceBox[3]) / 2];
  const R = Math.max(faceBox[2] - faceBox[0], faceBox[3] - faceBox[1]) / 2;
  const neck = [C[0], faceBox[3]];
  const bodyBox = union(by(l => ["body", "neck", "arm", "skirt"].includes(l.role)));
  const bodyBottom = [C[0], bodyBox ? bodyBox[3] : model.height];

  const eyes = {};
  for (const side of ["L", "R"]) {
    const base = by(l => l.side === side && (l.role === "eye_white" || l.role === "eye"));
    const box = union(base) || union(by(l => l.side === side && (l.role === "iris" || l.role === "lash")));
    if (!box) continue;
    eyes[side] = {
      box, w: box[2] - box[0], h: box[3] - box[1],
      lineY: box[1] + (box[3] - box[1]) * 0.62,   // 눈을 감을 때 눈꺼풀이 닫히는 높이
      hasWhite: by(l => l.side === side && l.role === "eye_white").length > 0,
      hasClosed: by(l => l.side === side && l.role === "eye_closed").length > 0,
    };
  }
  const mouthBox = union(by(l => l.role === "mouth" || l.role === "mouth_open"));
  const hasMouthOpen = by(l => l.role === "mouth_open").length > 0;
  const hasMouthHalf = by(l => l.role === "mouth_half").length > 0;
  // 모음 입 모양 그림 (아 · 이 · 우 · 에 · 오) — 2개 이상 있으면 말하는 글자에 맞춰 입 모양을 고름
  const vowels = new Set(layers.filter(l => VOWEL_OF[l.role]).map(l => VOWEL_OF[l.role]));

  for (const ly of layers) {
    // '기타'는 머리 폴더 안에 있거나 얼굴 근처에 있으면 머리와 함께 움직임
    ly.isHead = HEAD_ROLES.has(ly.role) || (ly.role === "other" &&
      (ly.folders.some(f => HEADISH_FOLDER.test(f)) || Math.hypot(ly.cx - C[0], ly.cy - C[1]) < R * 1.2));
    ly.isBody = ly.role !== "background";
    if (ly.depth === undefined) ly.depth = RULES.depth[ly.role] ?? 0.3;
    if (ly.sway === undefined) ly.sway = RULES.sway[ly.role] ?? 0;
    ly.physKey = ly.sway > 0 ? ly.role + (ly.side || "") : null;
  }
  const HW = Math.max(1, (faceBox[2] - faceBox[0]) / 2), HH = Math.max(1, (faceBox[3] - faceBox[1]) / 2);
  // 머리카락은 정수리 · 관자놀이에 붙어 있음 → 뒷머리 · 옆머리는 눈 높이 아래부터 흔들림
  const hairRoot = C[1] - HH * 0.2;
  // 가슴 위치: 얼굴 크기로 어림 (턱에서 머리 하나 아래, 좌우로 얼굴 폭의 0.4씩). model.json의 anchors.chest가 있으면 그걸 씀
  const faceW = faceBox[2] - faceBox[0], faceH = faceBox[3] - faceBox[1];
  const ch = (model.anchors && model.anchors.chest) || null;
  const chest = ch ? { x: ch[0], y: ch[1], dx: ch[2], r: ch[3] }
    : { x: C[0], y: faceBox[3] + faceH * 0.95, dx: faceW * 0.42, r: faceW * 0.44 };
  rig = { C, R, HW, HH, neck, bodyBottom, eyes, mouthBox, hasMouthOpen, hasMouthHalf, hairRoot,
          vowels, vowelMode: vowels.size > 1, chest, phys: {},
          bust: { y: 0, vy: 0, x: 0, vx: 0, ty: null, tx: null } };
  // 머리핀 · 리본은 그 밑의 머리카락에 붙여서 같이 움직임 (전문 Live2D에서 장식을 머리카락 디포머 안에 넣는 것과 같음)
  for (const ly of layers) {
    ly.attach = null;
    if (ly.role !== "accessory") continue;
    // 그려지는 순서로 바로 밑에 있는 머리카락부터 찾음 (핀이 앞머리 위에 있으면 앞머리에 붙음)
    const hairs = layers.slice(0, layers.indexOf(ly)).reverse()
      .filter(h => ["front_hair", "side_hair", "back_hair"].includes(h.role) && h.visible);
    let best = hairs.find(h => overlap(ly, h) > 0.5) || null;
    if (!best) {
      let bestHit = 0.2;
      for (const h of hairs) { const hit = overlap(ly, h); if (hit > bestHit) { best = h; bestHit = hit; } }
    }
    ly.attach = best;
  }
  for (const ly of layers) if (ly.physKey && !rig.phys[ly.physKey]) rig.phys[ly.physKey] = { a: 0, v: 0 };
  checkRig();
}

// ───────────── 물리 (머리카락 · 옷자락 흔들림) ─────────────
let lastHead = null;
function stepPhysics(dt, t) {
  // 머리카락 끝을 '고개를 스프링으로 따라오는 추'로 생각함:
  // 고개가 움직이면 끝이 늦게 따라오다가 지나쳤다 돌아옴 (그 차이만큼 휘어짐)
  const hx = P.angleX * 0.9 + P.bodyAngleX * 2 + P.angleZ * 1.2;
  lastHead = hx;
  for (const key in rig.phys) {
    const s = rig.phys[key];
    if (s.p === undefined) { s.p = hx; s.pv = 0; }
    const soft = key.startsWith("back") ? 1.0 : key.startsWith("side") ? 0.85 : 0.6;
    const k = 60 - soft * 35;                 // 부드러울수록 늦게 따라옴
    const c = 2 * Math.sqrt(k) * 0.32;        // 살짝 출렁이게 (덜 멈추게)
    s.pv += (k * (hx - s.p) - c * s.pv) * dt;
    s.p += s.pv * dt;
    const wind = Math.sin(t * 1.3 + key.length) * 0.02 + Math.sin(t * 2.1 + key.length * 2) * 0.01;
    s.a = Math.max(-0.5, Math.min(0.5, (s.p - hx) * 0.014 * (0.6 + soft * 0.6))) + wind;
  }
  // 가슴: 몸이 움직이면 짧은 추처럼 살짝 늦게 따라오다 출렁 (Live2D의 '가슴 흔들림' 물리와 같은 방식)
  const b = rig.bust;
  // 몸이 움직이는 양 (숨쉬기 · 끄덕임 · 신나서 들썩임 · 몸 좌우)
  // 말할 때 몸이 살짝 들썩이는 것도 넣음 (입 벌림)
  const ty = P.breath * 1.0 - P.angleY / 30 * 1.5 + P.mouthOpen * 0.2;
  const tx = P.bodyAngleX / 10 + P.bodyAngleZ / 10 * 0.8 + P.angleX / 30 * 0.6;
  if (b.ty === null) { b.y = ty; b.x = tx; }
  b.ty = ty; b.tx = tx;
  const k = 40, c = 2 * Math.sqrt(k) * 0.1;   // 부드럽고 잘 출렁이게
  b.vy += (k * (ty - b.y) - c * b.vy) * dt; b.y += b.vy * dt;
  b.vx += (k * 0.8 * (tx - b.x) - c * b.vx) * dt; b.x += b.vx * dt;
}

// 가슴 한쪽이 그 점을 얼마나 움직이는지 (가운데 · 아래쪽 1 → 가장자리 0, 윗부분은 쇄골 쪽에 붙어 있어 0)
function bustWeight(x, y) {
  const ch = rig.chest;
  let best = 0;
  for (const sx of [-1, 1]) {
    const u = (x - (ch.x + sx * ch.dx)) / ch.r, v = (y - ch.y) / (ch.r * 0.9);
    const q = u * u + v * v;
    if (q >= 1) continue;
    const w = (1 - q) * (1 - q) * smooth(-0.8, 0.25, v);
    if (w > best) best = w;
  }
  return best;
}

// ───────────── 그물 점 움직이기 ─────────────
const smooth = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

// 머리를 공처럼 봤을 때 그 점이 얼마나 앞으로 나와 있는지 (얼굴 가운데 1 → 얼굴 가장자리 · 귀 · 머리 옆 0)
function headBulge(x, y) {
  const u = (x - rig.C[0]) / rig.HW, v = (y - rig.C[1]) / (rig.HH * 1.25);
  const w = Math.max(0, 1 - u * u - v * v);
  return w * (2 - w);
}
function headExtra(ly) {
  // 레이어마다 따로 깊이를 바꿨으면(저장한 값) 그 비율을 따름
  const base = HEAD_EXTRA[ly.role] || 0;
  const def = RULES.depth[ly.role];
  if (!base || def === undefined || ly.depth === def || !def) return base;
  return base * ly.depth / def;
}

function deform(ly) {
  const { C, R, neck, bodyBottom, eyes } = rig;
  const ax = P.angleX / 30, ay = P.angleY / 30;
  const rz = -P.angleZ * Math.PI / 180, cz = Math.cos(rz), sz = Math.sin(rz);
  const bz = -P.bodyAngleZ * Math.PI / 180, cbz = Math.cos(bz), sbz = Math.sin(bz);
  const eye = ly.side && eyes[ly.side];
  const open = ly.side === "R" ? P.eyeROpen : P.eyeLOpen;
  // 장식은 붙어 있는 머리카락(src)의 흔들림 · 고개 움직임을 그대로 따라감
  const src = ly.attach || ly;
  const phys = src.physKey ? rig.phys[src.physKey].a : 0;
  const [st, sb] = [src.bbox[1], src.bbox[3]];
  const swayTop = (src.role === "back_hair" || src.role === "side_hair") ? Math.max(st, rig.hairRoot) : st;
  const role = ly.role;
  const mb = rig.mouthBox;
  const rest = ly.rest, pos = ly.pos;
  const [l, t, r, b] = ly.bbox;

  for (let k = 0; k < rest.length; k += 2) {
    let x = rest[k], y = rest[k + 1];

    // 1) 부위별 움직임
    if (EYE_PARTS.has(role) && eye) {
      if (role === "iris") {
        x += P.eyeBallX * eye.w * 0.16;
        y += P.eyeBallY * eye.h * 0.14;
        if (!eye.hasWhite) y = eye.lineY + (y - eye.lineY) * Math.max(open, 0.02);
      } else if (role === "eye_white" || role === "eye") {
        y = eye.lineY + (y - eye.lineY) * Math.max(open, 0.02);
      } else if (role === "lash") {
        // 전문 Live2D의 눈 감기: 윗눈꺼풀 선이 내려오면서 둥근 활 모양이 펴짐 (가운데가 더 많이 내려옴)
        const c = (t + b) / 2;
        const u = (rest[k] - (eye.box[0] + eye.box[2]) / 2) / (eye.w / 2);
        y = c + (y - c) * (0.55 + 0.45 * open) + (1 - open) * (eye.lineY - c);
        y += (1 - open) * eye.h * 0.18 * Math.max(0, 1 - u * u);
      }
    } else if (role === "brow") {
      const eh = eye ? eye.h : R * 0.2;
      y += -P.browY * eh * 0.35 + (1 - open) * eh * 0.1;
    } else if (rig.vowelMode && VOWEL_OF[role] && mb) {
      // 모음 그림: 그 모음을 끝까지 벌렸을 때 원래 크기, 덜 벌리면 위쪽을 붙인 채 살짝 줄어듦
      const r = Math.min(1, P.mouthOpen / VOWEL_OPEN[VOWEL_OF[role]]);
      y = t + (y - t) * (0.7 + 0.3 * r);
      x = ly.cx + (x - ly.cx) * (0.94 + 0.06 * r);
    } else if ((role === "mouth_open" || role === "mouth_inner") && mb) {
      const m = P.mouthOpen;
      if (rig.hasMouthHalf) {
        // 전문 모델처럼 '다문 입 → 조금 벌린 입 → 벌린 입' 단계 그림을 이어 붙임 → 크게 찌그러뜨릴 필요 없음
        const s = smooth(0.45, 1, m);
        y = t + (y - t) * (0.78 + 0.22 * s);
        x = ly.cx + (x - ly.cx) * (0.92 + 0.08 * s);
      } else {
        y = t + (y - t) * (0.35 + 0.65 * m);
        x = ly.cx + (x - ly.cx) * (0.85 + 0.15 * m);
      }
    } else if (role === "mouth_half" && mb) {
      y = t + (y - t) * (0.88 + 0.12 * smooth(0.04, 0.45, P.mouthOpen));
    } else if (role === "mouth" && !rig.hasMouthOpen) {
      // 벌린 입 레이어가 없으면 다문 입을 위아래로 늘려서 흉내
      const c = (t + b) / 2;
      y = c + (y - c) * (1 + P.mouthOpen * 1.6) + P.mouthOpen * ly.h * 0.4;
    }
    // 입꼬리: 가운데는 그대로, 양 끝을 올리거나(웃음) 내림(삐짐)
    if (role === "mouth" && mb && P.smile !== 0) {
      const mw = Math.max(1, (mb[2] - mb[0]) / 2), mcx = (mb[0] + mb[2]) / 2;
      const u = Math.min(1.2, Math.abs(rest[k] - mcx) / mw);
      y -= P.smile * u * u * Math.max(mb[3] - mb[1], R * 0.05) * 0.7;
    } else if ((VOWEL_OF[role] || role === "mouth_half" || role === "mouth_inner") && P.smile !== 0) {
      // 그려 넣은 벌린 입은 모양이 이미 있어서 입꼬리만 살짝 (세게 올리면 V자로 꺾임)
      const mw = Math.max(1, ly.w / 2);
      const u = Math.min(1, Math.abs(rest[k] - ly.cx) / mw);
      y -= P.smile * u * u * Math.min(ly.h, R * 0.08) * 0.25;
    } else if (role === "body" || role === "neck" || role === "arm") {
      y = bodyBottom[1] + (y - bodyBottom[1]) * (1 + P.breath * 0.006);
      if (role === "arm") x += (x < C[0] ? -1 : 1) * P.breath * 1.2;
      if (role === "body") {
        const w = bustWeight(rest[k], rest[k + 1]);
        if (w > 0) {
          const B = rig.bust, r = rig.chest.r;
          const ly_ = Math.max(-1, Math.min(1, B.y - B.ty)), lx = Math.max(-1, Math.min(1, B.x - B.tx));
          y += w * r * (ly_ * 0.7 - P.breath * 0.12);   // 늦게 따라오는 출렁임 + 숨 들이쉴 때 올라감
          x += w * r * lx * 0.4;
        }
      }
    }

    // 2) 흔들림 (뿌리는 고정, 끝으로 갈수록 크게)
    if (phys !== 0) {
      const tt = Math.max(0, (rest[k + 1] - swayTop) / Math.max(1, sb - swayTop));
      const amt = Math.pow(tt, 1.6) * src.sway;
      x += phys * (sb - st) * 0.55 * amt;
      y -= Math.abs(phys) * (sb - st) * 0.08 * amt;
    }

    // 3) 고개 — 전문 Live2D 모델처럼 '머리 전체를 감싸는 큰 틀 하나'로 움직임
    //    얼굴 · 귀 · 머리카락 · 장식이 같은 자리에 있으면 똑같이 움직이므로 서로 떨어지지 않음.
    //    눈 · 코 · 입 · 앞머리만 그 위에서 조금 더 움직임 (얼굴 가장자리로 갈수록 0 → 틈이 안 생김)
    if (ly.isHead) {
      const z = headBulge(rest[k], rest[k + 1]);
      const extra = headExtra(src) * z;
      const dx = ax * R * (HEAD_SHIFT + HEAD_BULGE * z + extra);
      const dy = ay * R * (HEAD_SHIFT * 0.85 + HEAD_BULGE * 0.8 * z + extra * 0.8);
      x += dx;
      y += dy;
      // 기울기: 목을 중심으로 회전
      const ox = x - neck[0], oy = y - neck[1];
      x = neck[0] + ox * cz - oy * sz;
      y = neck[1] + ox * sz + oy * cz;
    }

    // 4) 몸 (몸 전체가 아래를 중심으로 기울고 좌우로 살짝)
    if (ly.isBody) {
      const lift = Math.max(0, Math.min(1, (bodyBottom[1] - rest[k + 1]) / Math.max(1, bodyBottom[1] - C[1])));
      x += P.bodyAngleX * R * 0.012 * lift * (0.6 + 0.4 * ly.depth);
      y -= P.breath * R * 0.015 * lift;
      const ox = x - bodyBottom[0], oy = y - bodyBottom[1];
      x = bodyBottom[0] + ox * cbz - oy * sbz;
      y = bodyBottom[1] + ox * sbz + oy * cbz;
    }
    pos[k] = x; pos[k + 1] = y;
  }
}

function layerAlpha(ly) {
  if (!ly.visibleNow) return 0;
  const open = ly.side === "R" ? P.eyeROpen : P.eyeLOpen;
  const eye = ly.side && rig.eyes[ly.side];
  switch (ly.role) {
    case "eye_closed": return smooth(0.35, 0.1, open);
    case "eye_white": case "iris": case "eye": return smooth(0.06, 0.2, open);
    // 감은 눈 그림이 거의 다 덮은 뒤에야 뜬 눈 선을 지움 (반투명 두 장이 겹쳐 보이지 않게)
    case "lash": return eye && eye.hasClosed ? 1 - smooth(0.2, 0.1, open) : 1;
    // 위 단계 그림을 아래 그림 위에 덮어 가며 바꿈 (아래 그림은 위 그림이 다 덮은 뒤에 사라짐 → 중간에 비치거나 겹쳐 보이지 않음)
    case "mouth_half":
      if (rig.vowelMode) return 0;
      return smooth(0.04, 0.16, P.mouthOpen) * (1 - smooth(0.5, 0.58, P.mouthOpen));
    case "mouth_open": case "mouth_i": case "mouth_u": case "mouth_e": case "mouth_o":
      if (rig.vowelMode) return ly.vowelAlpha || 0;
      if (ly.role !== "mouth_open") return 0;
      return rig.hasMouthHalf ? smooth(0.42, 0.54, P.mouthOpen) : smooth(0.08, 0.3, P.mouthOpen);
    case "mouth_inner": return smooth(0.08, 0.3, P.mouthOpen);
    case "mouth":
      if (!rig.hasMouthOpen && !rig.hasMouthHalf && !rig.vowelMode) return 1;
      return rig.hasMouthHalf || rig.vowelMode ? 1 - smooth(0.06, 0.16, P.mouthOpen) : 1 - smooth(0.25, 0.35, P.mouthOpen);
    case "blush": return 0.6 + 0.4 * P.blush;
  }
  return 1;
}

// ───────────── 그리기 ─────────────
const view = { scale: 1, ox: 0, oy: 0, user: false };

function resize() {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    if (!view.user) resetView();
  }
}

function resetView() {
  if (!model) return;
  view.user = false;
  // 그림판 전체가 아니라 '캐릭터가 그려진 곳'에 맞춤 → 전신도 크게 보임
  const box = union(layers.filter(l => l.role !== "background" && l.visible)) || [0, 0, model.width, model.height];
  const bw = box[2] - box[0], bh = box[3] - box[1];
  // 상반신처럼 아래가 잘린 그림이면 잘린 선을 화면 맨 아래에 붙임 (방송 화면처럼, 잘린 선이 안 보이게)
  const cropped = box[3] >= model.height - 3;
  const pad = OBS ? 1 : 0.94;
  view.scale = Math.min(canvas.width / bw, canvas.height / bh) * pad;
  view.ox = canvas.width / 2 - (box[0] + bw / 2) * view.scale;
  view.oy = cropped ? canvas.height - box[3] * view.scale
                    : canvas.height / 2 - (box[1] + bh / 2) * view.scale;
}

function draw() {
  gl.viewport(0, 0, canvas.width, canvas.height);
  gl.clearColor(0, 0, 0, 0);
  gl.clearStencil(0);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.STENCIL_BUFFER_BIT);
  gl.uniform2f(loc.uView, canvas.width, canvas.height);
  gl.uniform2f(loc.uOffset, view.ox, view.oy);
  gl.uniform1f(loc.uScale, view.scale);
  gl.uniform1i(loc.uTex, 0);

  for (const ly of layers) {
    const a = layerAlpha(ly);
    if (a <= 0.001) {
      // 투명해도 흰자는 눈동자 가림판(스텐실)을 위해 그려야 함 → 아래에서 처리
      if (ly.role !== "eye_white") continue;
    }
    deform(ly);
    gl.bindBuffer(gl.ARRAY_BUFFER, ly.posBuf);
    gl.bufferData(gl.ARRAY_BUFFER, ly.pos, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(loc.aPos);
    gl.vertexAttribPointer(loc.aPos, 2, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, ly.uvBuf);
    gl.enableVertexAttribArray(loc.aUV);
    gl.vertexAttribPointer(loc.aUV, 2, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ly.idxBuf);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, ly.tex);

    // 눈동자는 흰자 밖으로 안 나가게 (흰자 모양으로 잘라냄)
    const ref = ly.side === "R" ? 2 : 1;
    const eye = ly.side && rig.eyes[ly.side];
    if (ly.role === "eye_white") {
      gl.enable(gl.STENCIL_TEST);
      gl.stencilFunc(gl.ALWAYS, ref, 0xff);
      gl.stencilOp(gl.KEEP, gl.KEEP, gl.REPLACE);
    } else if (ly.role === "iris" && eye && eye.hasWhite) {
      gl.enable(gl.STENCIL_TEST);
      gl.stencilFunc(gl.EQUAL, ref, 0xff);
      gl.stencilOp(gl.KEEP, gl.KEEP, gl.KEEP);
    } else {
      gl.disable(gl.STENCIL_TEST);
    }
    if (ly.role === "eye_white" && a <= 0.001) gl.colorMask(false, false, false, false);
    (BLEND[ly.blend] || BLEND.normal)();
    gl.uniform1f(loc.uAlpha, ly.role === "eye_white" && a <= 0.001 ? 1 : a);
    gl.uniform1f(loc.uCut, ly.role === "eye_white" ? 0.02 : 0.0);
    const f = ly.flash > 0 ? (Math.sin(performance.now() / 70) > 0 ? 1 : 0) : 0;
    gl.uniform3f(loc.uTint, f, f * 0.3, f * 0.6);
    gl.drawElements(gl.TRIANGLES, ly.count, gl.UNSIGNED_SHORT, 0);
    gl.colorMask(true, true, true, true);
  }
  gl.disable(gl.STENCIL_TEST);
}

// ───────────── 자동 움직임 · 마우스 · 마이크 ─────────────
const opt = { idle: true, mouse: false, mic: false, talk: false };
const mouse = { x: 0, y: 0, inside: false };
let blink = { next: 1.5, t: -1 };
let gaze = { x: 0, y: 0, tx: 0, ty: 0, next: 1 };
let micLevel = 0, analyser = null, micData = null;
let mouthTarget = 0;

// ── 표정 (하루 두뇌가 보내거나 버튼으로 고름) ──
// eye: 눈 뜬 정도 배율, tilt: 고개 기울기, lookX/lookY: 시선, bob: 신나서 끄덕임, mouth: 말 안 할 때 입 벌림
const EXPR = {
  neutral:   { label: "기본", smile: 0, browY: 0, eye: 1, blush: 0, tilt: 0, lookX: 0, lookY: 0, bob: 0, mouth: 0 },
  smile:     { label: "웃음", smile: 0.75, browY: 0.15, eye: 0.82, blush: 0.3, tilt: 3, lookX: 0, lookY: 0, bob: 0, mouth: 0 },
  excited:   { label: "신남", smile: 1, browY: 0.7, eye: 1, blush: 0.5, tilt: 0, lookX: 0, lookY: -0.1, bob: 1, mouth: 0.15 },
  pout:      { label: "삐짐", smile: -0.7, browY: -0.7, eye: 0.78, blush: 1, tilt: 8, lookX: 0.7, lookY: 0, bob: 0, mouth: 0 },
  surprised: { label: "놀람", smile: 0, browY: 1, eye: 1, blush: 0, tilt: -2, lookX: 0, lookY: -0.1, bob: 0, mouth: 0.35 },
  sad:       { label: "슬픔", smile: -0.5, browY: 0.35, eye: 0.68, blush: 0, tilt: -4, lookX: 0, lookY: 0.4, bob: 0, mouth: 0 },
  shy:       { label: "부끄", smile: 0.35, browY: 0.1, eye: 0.7, blush: 1, tilt: -6, lookX: -0.4, lookY: 0.45, bob: 0, mouth: 0 },
};
const exprNow = Object.assign({}, EXPR.neutral);
let exprName = "neutral", exprUntil = 0;
let talkUntil = 0, audioEl = null, audioAnalyser = null, audioData = null, audioCtx = null;

function setExpression(name, holdSec) {
  if (!EXPR[name]) return;
  exprName = name;
  exprUntil = performance.now() / 1000 + (holdSec ?? 4);
  highlightExprButton();
}

// 두뇌가 보낸 명령 처리: { expression, seconds(말하는 시간), hold(표정 유지), audio(소리 주소) }
function handleCommand(ev) {
  const now = performance.now() / 1000;
  if (ev.seconds) talkUntil = now + ev.seconds;
  if (ev.seconds || ev.audio) talkLine = (ev.text && ev.seconds && !ev.audio) ? buildTalkLine(String(ev.text), ev.seconds, now) : null;
  if (ev.audio) playAudio(ev.audio);
  if (ev.expression) setExpression(ev.expression, ev.hold ?? (ev.seconds || 0) + 3);
}

function getAudioCtx() {
  if (!audioCtx) audioCtx = new AudioContext();
  if (audioCtx.state === "suspended") audioCtx.resume();
  return audioCtx;
}

// 하루 목소리(TTS 파일)를 재생하면서 그 소리 크기로 입을 움직임. OBS 브라우저 소스는 이 소리도 같이 내보냄
function playAudio(url) {
  const ctx = getAudioCtx();
  if (audioEl) audioEl.pause();
  audioEl = new Audio(url);
  if (!audioAnalyser) {
    audioAnalyser = ctx.createAnalyser();
    audioAnalyser.fftSize = 1024;
    audioData = new Float32Array(audioAnalyser.fftSize);
    audioAnalyser.connect(ctx.destination);
  }
  ctx.createMediaElementSource(audioEl).connect(audioAnalyser);
  audioEl.onended = () => { audioEl = null; };
  audioEl.play().catch(e => console.warn("소리 재생 실패 (화면을 한 번 클릭해 주세요):", e.message));
}

function rmsLevel(an, data) {
  an.getFloatTimeDomainData(data);
  let sum = 0; for (const v of data) sum += v * v;
  return Math.min(1, Math.max(0, (Math.sqrt(sum / data.length) - 0.01) * 9));
}

function connectBrain() {
  const es = new EventSource("/api/events");
  es.onmessage = (m) => { try { handleCommand(JSON.parse(m.data)); } catch (e) { console.warn(e); } };
  // 서버가 꺼졌다 켜지면 EventSource가 알아서 다시 연결함
}

function setAuto(name, value, rate, dt) {
  if (manual[name]) return;
  P[name] += (value - P[name]) * Math.min(1, rate * dt);
}

function animate(dt, t) {
  // 표정: 유지 시간이 지나면 기본으로 천천히 돌아감
  if (exprName !== "neutral" && t > exprUntil) { exprName = "neutral"; highlightExprButton(); }
  const target = EXPR[exprName];
  for (const k in exprNow) if (k !== "label") exprNow[k] += (target[k] - exprNow[k]) * Math.min(1, dt * 5);

  // 눈 깜빡임
  if (opt.idle) {
    blink.next -= dt;
    if (blink.next <= 0 && blink.t < 0) { blink.t = 0; blink.next = 2 + Math.random() * 4; }
  }
  let eyeOpen = 1;
  if (blink.t >= 0) {
    blink.t += dt;
    const d = 0.16;
    eyeOpen = blink.t < d / 2 ? 1 - blink.t / (d / 2) : Math.min(1, (blink.t - d / 2) / (d * 0.8));
    if (blink.t > d * 1.4) blink.t = -1;
  }
  eyeOpen *= exprNow.eye;
  if (!manual.eyeLOpen) P.eyeLOpen = eyeOpen;
  if (!manual.eyeROpen) P.eyeROpen = eyeOpen;
  setAuto("smile", exprNow.smile, 8, dt);
  setAuto("browY", exprNow.browY, 8, dt);
  setAuto("blush", exprNow.blush, 4, dt);

  // 고개 · 시선
  let hx = 0, hy = 0, hz = 0;
  if (opt.idle) {
    hx = Math.sin(t * 0.37) * 5 + Math.sin(t * 0.91) * 2;
    hy = Math.sin(t * 0.29 + 1) * 3;
    hz = Math.sin(t * 0.23 + 2) * 2.5;
    gaze.next -= dt;
    if (gaze.next <= 0) { gaze.tx = (Math.random() - 0.5) * 0.6; gaze.ty = (Math.random() - 0.5) * 0.4; gaze.next = 1 + Math.random() * 2.5; }
  } else { gaze.tx = 0; gaze.ty = 0; }
  if (opt.mouse && mouse.inside && rig) {
    const sx = view.ox + rig.C[0] * view.scale, sy = view.oy + rig.C[1] * view.scale;
    const nx = Math.max(-1, Math.min(1, (mouse.x - sx) / (canvas.width * 0.4)));
    const ny = Math.max(-1, Math.min(1, (mouse.y - sy) / (canvas.height * 0.4)));
    hx = nx * 25; hy = -ny * 20; hz = -nx * 5;
    gaze.tx = nx; gaze.ty = ny;
  }
  hz += exprNow.tilt;
  hx += exprNow.lookX * 12;
  hy += -exprNow.lookY * 10 + Math.sin(t * 9) * 3 * exprNow.bob;
  const gx = Math.max(-1, Math.min(1, gaze.tx + exprNow.lookX)), gy = Math.max(-1, Math.min(1, gaze.ty + exprNow.lookY));
  gaze.x += (gx - gaze.x) * Math.min(1, dt * 12);
  gaze.y += (gy - gaze.y) * Math.min(1, dt * 12);
  setAuto("angleX", hx, 6, dt); setAuto("angleY", hy, 6, dt); setAuto("angleZ", hz, 6, dt);
  setAuto("bodyAngleX", hx * 0.25, 4, dt); setAuto("bodyAngleZ", hz * 0.3, 4, dt);
  if (!manual.eyeBallX) P.eyeBallX = gaze.x;
  if (!manual.eyeBallY) P.eyeBallY = gaze.y;
  if (!manual.breath) P.breath = opt.idle ? (Math.sin(t * Math.PI * 2 / 3.6) + 1) / 2 : 0;

  // 입: 하루 목소리 파일 > 마이크 > 대사 글자(두뇌가 보낸 문장) > 말하는 흉내 > 표정
  // 크기(얼마나 벌릴지)와 모양(아 · 이 · 우 · 에 · 오)을 같이 정함
  let vowel = vowelNow;
  if (talkLine && t > talkLine[talkLine.length - 1].end) talkLine = null;
  if (audioEl && audioAnalyser) {
    mouthTarget = rmsLevel(audioAnalyser, audioData);
    if (mouthTarget > 0.15) vowel = guessVowel(audioAnalyser);
  } else if (opt.mic && analyser) {
    micLevel = rmsLevel(analyser, micData);
    mouthTarget = micLevel;
    if (micLevel > 0.15) vowel = guessVowel(analyser);
  } else if (talkLine && t >= talkLine[0].start) {
    const u = talkLine.find(x => t < x.end) || talkLine[talkLine.length - 1];
    const f = (t - u.start) / Math.max(0.001, u.end - u.start);
    if (!u.v) mouthTarget = 0;
    else {
      vowel = u.v;
      // ㅁ·ㅂ·ㅍ는 입술을 먼저 붙였다 떼고, 글자 끝에서 살짝 닫혀 다음 글자와 구분됨
      mouthTarget = (u.close && f < 0.3) ? 0 : u.open * (f > 0.8 ? 0.7 : 1);
    }
  } else if (opt.talk || t < talkUntil) {
    if (Math.random() < dt * 9) {
      mouthTarget = Math.random() < 0.2 ? 0 : 0.3 + Math.random() * 0.7;
      vowel = "aaieuo"[Math.floor(Math.random() * 6)];
    }
  } else { mouthTarget = exprNow.mouth; vowel = "a"; }
  vowelNow = vowel;
  setAuto("mouthOpen", mouthTarget, 18, dt);
  updateVowelAlpha(dt);

  stepPhysics(dt, t);
}

// 모음 그림끼리 부드럽게 바뀌게 섞는 비율 → 레이어마다 투명도
function updateVowelAlpha(dt) {
  if (!rig || !rig.vowelMode) return;
  const want = pickVowel(vowelNow);
  for (const k in vowelW) vowelW[k] += ((k === want ? 1 : 0) - vowelW[k]) * Math.min(1, dt * 22);
  const sum = Object.values(vowelW).reduce((s, w) => s + w, 0) || 1;
  const o = smooth(0.05, 0.18, P.mouthOpen);
  // 위에 그려지는 그림부터: 보이는 몫 = 투명도 × (위 그림들이 남긴 몫)
  const order = [];
  for (let i = layers.length - 1; i >= 0; i--) {
    const v = VOWEL_OF[layers[i].role];
    if (v && !order.includes(v)) order.push(v);
  }
  let rem = 1;
  const alpha = {};
  for (const v of order) {
    // 거의 안 섞인 모양은 아예 숨김 (모양마다 크기가 달라서 위 그림 밖으로 삐져나오지 않게)
    const w = (vowelW[v] || 0) / sum;
    const want = o * w;
    alpha[v] = (w > 0.04 && rem > 1e-4) ? Math.min(1, want / rem) : 0;
    rem *= 1 - alpha[v];
  }
  for (const ly of layers) if (VOWEL_OF[ly.role]) ly.vowelAlpha = alpha[VOWEL_OF[ly.role]] || 0;
}

async function startMic() {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const ctx = new AudioContext();
    analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    micData = new Float32Array(analyser.fftSize);
    ctx.createMediaStreamSource(stream).connect(analyser);
  } catch (e) {
    alert("마이크를 쓸 수 없어요: " + e.message);
    document.getElementById("optMic").checked = false;
    opt.mic = false;
  }
}

// ───────────── 조절판(UI) ─────────────
function buildExprButtons() {
  const box = document.getElementById("exprButtons");
  for (const [name, e] of Object.entries(EXPR)) {
    const btn = document.createElement("button");
    btn.textContent = e.label;
    btn.dataset.expr = name;
    btn.onclick = () => { getAudioCtx(); setExpression(name, 6); };
    box.appendChild(btn);
  }
  document.getElementById("btnTalk").onclick = () => { talkUntil = performance.now() / 1000 + 3; };
  highlightExprButton();
}
function highlightExprButton() {
  for (const b of document.querySelectorAll("#exprButtons button")) b.classList.toggle("on", b.dataset.expr === exprName);
}

const sliderEls = {};
function buildSliders() {
  const box = document.getElementById("sliders");
  for (const [k, p] of Object.entries(PARAMS)) {
    const row = document.createElement("div");
    row.className = "slider";
    row.innerHTML = `<span>${p.label}</span><input type="range" min="${p.min}" max="${p.max}" step="${(p.max - p.min) / 200}"><output></output>`;
    const input = row.querySelector("input");
    input.addEventListener("input", () => { manual[k] = true; P[k] = parseFloat(input.value); row.classList.add("manual"); });
    box.appendChild(row);
    sliderEls[k] = { row, input, out: row.querySelector("output") };
  }
  document.getElementById("btnAuto").onclick = () => {
    for (const k in manual) delete manual[k];
    for (const s of Object.values(sliderEls)) s.row.classList.remove("manual");
  };
}
function updateSliders() {
  for (const [k, s] of Object.entries(sliderEls)) {
    if (document.activeElement !== s.input) s.input.value = P[k];
    s.out.textContent = Math.abs(PARAMS[k].max) > 1 ? P[k].toFixed(0) : P[k].toFixed(2);
  }
}

function buildLayerList() {
  const box = document.getElementById("layers");
  box.innerHTML = "";
  const roles = Object.keys(RULES.labels);
  // 앞(위) 레이어부터 보여 줌 — 포토샵 레이어 창과 같은 순서
  for (const ly of [...layers].reverse()) {
    const row = document.createElement("div");
    row.className = "layer" + (ly.role === "other" ? " other" : "") + (ly.manual ? " edited" : "");
    const folder = ly.folders.length ? `<small>${ly.folders.join(" / ")} / </small>` : "";
    row.innerHTML = `<input type="checkbox" title="보이기" ${ly.visible ? "checked" : ""}>
      <span class="name" title="${ly.folders.concat(ly.name).join(" / ")}">${folder}${escapeHtml(ly.name)}${ly.side ? ` <small>(${ly.side === "L" ? "왼" : "오른"})</small>` : ""}</span>
      <select>${roles.map(r => `<option value="${r}" ${r === ly.role ? "selected" : ""}>${RULES.labels[r]}</option>`).join("")}</select>`;
    const [chk, , sel] = row.children;
    chk.onchange = () => { ly.visible = chk.checked; ly.manual = true; refreshVisibility(); row.classList.add("edited"); };
    sel.onchange = () => {
      ly.role = sel.value; ly.manual = true;
      ly.depth = RULES.depth[ly.role] ?? 0.3; ly.sway = RULES.sway[ly.role] ?? 0;
      if (HIDDEN_ROLES.includes(ly.role)) { ly.visible = true; chk.checked = true; }
      refreshVisibility(); computeRig(); row.classList.add("edited");
      row.classList.toggle("other", ly.role === "other");
    };
    row.onmouseenter = () => { ly.flash = 1; };
    row.onmouseleave = () => { ly.flash = 0; };
    box.appendChild(row);
  }
  refreshVisibility();
  const counts = {};
  for (const ly of layers) counts[ly.role] = (counts[ly.role] || 0) + 1;
  document.getElementById("summary").textContent = `${layers.length}개`;
}

// 벌린 입 · 감은 눈은 PSD에서 숨겨져 있어도 조절값으로 켜고 끔
function refreshVisibility() {
  for (const ly of layers) {
    ly.visibleNow = ly.visible || HIDDEN_ROLES.includes(ly.role);
  }
}

function checkRig() {
  if (OBS) return;
  const w = [];
  const has = (r) => layers.some(l => l.role === r);
  if (!has("face")) w.push("얼굴 레이어를 못 찾았어요. 고개 움직임 중심이 어긋날 수 있어요.");
  if (!has("eye_white") && !has("eye")) w.push("눈(흰자) 레이어가 없어요. 눈 깜빡임이 약하게 보일 수 있어요.");
  if (!has("mouth") && !has("mouth_open")) w.push("입 레이어가 없어요. 립싱크가 안 돼요.");
  else if (!has("mouth_open")) w.push("벌린 입 레이어가 없어서 다문 입을 늘려서 흉내 내요. 벌린 입을 따로 그려 두면 훨씬 자연스러워요.");
  const n = layers.filter(l => l.role === "other").length;
  if (n) w.push(`'기타'로 분류된 레이어가 ${n}개 있어요 (주황색). 역할을 골라 주세요.`);
  document.getElementById("warnings").innerHTML = w.map(x => `<div>⚠ ${x}</div>`).join("");
}

async function save() {
  const KEEP = ["id", "name", "folders", "file", "bbox", "visible", "blend", "role", "side", "depth", "sway", "manual"];
  const out = Object.assign({}, model, {
    layers: layers.map(ly => Object.fromEntries(KEEP.filter(k => ly[k] !== undefined).map(k => [k, ly[k]]))),
  });
  const res = await fetch(`/api/save?model=${encodeURIComponent(modelName)}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(out),
  });
  const el = document.getElementById("saveMsg");
  el.textContent = res.ok ? "저장했어요 ✓" : "저장 실패";
  setTimeout(() => (el.textContent = ""), 2500);
}

function updateObsUrl() {
  const el = document.getElementById("obsUrl");
  if (el) el.value = `${location.origin}${location.pathname}?model=${encodeURIComponent(modelName)}&obs=1`;
}

function escapeHtml(s) { return s.replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

function setBg(v) {
  document.getElementById("stage").className = "bg-" + v;
}

// ───────────── 시작 ─────────────
async function main() {
  if (OBS) document.body.classList.add("obs");
  RULES = await (await fetch("/api/rules")).json();
  HEAD_ROLES = new Set(RULES.head_roles);
  const names = await (await fetch("/api/models")).json();
  if (!names.length) {
    msg.innerHTML = "아직 변환한 모델이 없어요.<br>명령창에서 <b>python auto_rig.py 파일이름.psd</b> 를 실행해 주세요.";
    return;
  }
  const want = query.get("model");
  const name = names.includes(want) ? want : names[0];

  if (!OBS) {
    setBg("checker");
    const sel = document.getElementById("modelSelect");
    sel.innerHTML = names.map(n => `<option ${n === name ? "selected" : ""}>${escapeHtml(n)}</option>`).join("");
    sel.onchange = () => { history.replaceState(null, "", `?model=${encodeURIComponent(sel.value)}`); loadModel(sel.value); };
    buildSliders();
    buildExprButtons();
    canvas.addEventListener("click", () => getAudioCtx());  // 브라우저는 클릭 한 번 뒤에야 소리를 냄
    const bind = (id, key, fn) => { const el = document.getElementById(id); el.onchange = () => { opt[key] = el.checked; fn && fn(el.checked); }; };
    bind("optIdle", "idle");
    bind("optMouse", "mouse");
    bind("optMic", "mic", on => { if (on && !analyser) startMic(); });
    bind("optTalk", "talk");
    document.getElementById("bgSelect").onchange = e => setBg(e.target.value);
    document.getElementById("btnSave").onclick = save;

    // 끌어서 옮기기 · 휠로 확대 · 더블클릭으로 원래대로
    let drag = null;
    canvas.addEventListener("mousedown", e => { drag = { x: e.clientX, y: e.clientY }; });
    window.addEventListener("mouseup", () => { drag = null; });
    canvas.addEventListener("dblclick", resetView);
    canvas.addEventListener("wheel", e => {
      e.preventDefault();
      const dpr = devicePixelRatio || 1, f = Math.exp(-e.deltaY * 0.0015);
      const mx = e.offsetX * dpr, my = e.offsetY * dpr;
      view.ox = mx - (mx - view.ox) * f; view.oy = my - (my - view.oy) * f; view.scale *= f; view.user = true;
    }, { passive: false });
    canvas.addEventListener("mousemove", e => {
      if (drag) {
        const dpr = devicePixelRatio || 1;
        view.ox += (e.clientX - drag.x) * dpr; view.oy += (e.clientY - drag.y) * dpr; view.user = true;
        drag = { x: e.clientX, y: e.clientY };
      }
    });
  } else {
    opt.mouse = false;
    opt.talk = query.get("talk") === "1";
    if (query.get("mic") === "1") { opt.mic = true; startMic(); }
  }
  window.addEventListener("mousemove", e => {
    const r = canvas.getBoundingClientRect(), dpr = devicePixelRatio || 1;
    mouse.x = (e.clientX - r.left) * dpr; mouse.y = (e.clientY - r.top) * dpr; mouse.inside = true;
  });

  await loadModel(name);
  connectBrain();
  let last = performance.now();
  const frame = (now) => {
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    resize();
    if (layers.length) { animate(dt, now / 1000); draw(); }
    if (!OBS) updateSliders();
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

main().catch(e => { msg.textContent = "오류: " + e.message; console.error(e); });
