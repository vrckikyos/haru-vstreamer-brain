# CLAUDE.md — AI 버추얼 스트리머 '하루' 프로젝트 인수인계

> 이 파일은 Claude Code가 이 폴더를 열면 자동으로 읽어요. 새 대화에서도 여기 적힌 내용대로 이어서 작업합니다.
> 사람이 읽는 정리본: `제작과정_정리.md`(전체 과정) · `나중에_할_일.md`(다음 작업) · `하루_설정_정리.md`(캐릭터 한 장 정리)

## 1. 이 프로젝트는
- 치지직에서 방송할 **AI 버추얼 스트리머 '하루'의 두뇌**(성격 + 대답 + 학습)를 만드는 프로젝트. 지금은 1단계(캐릭터 만들기) 완료, 방송 프로그램 연결 전.
- 하루: 지구의 힙합이 좋아서 행성 '아델리아'에서 온, 행성에 생명을 불어넣는 여신. 가상 캐릭터.
- 앞을 못 봄(2026-12-06 새 컨셉): 눈의 빛을 아델리아 중심에 생명의 원천으로 심어서 늘 눈을 감고 있음. 청각 · 감각이 예민해져 소리의 파동으로 물체를 알아채고, 채팅은 목소리처럼 들림. 불쌍한 캐릭터로 다루지 않음(규칙 R013). 그림은 눈감음 · 시스루 베일(썼다 벗었다) 버전. 리깅은 Cubism 에디터로 하기로 함.
- **'학습' = 모델 재훈련이 아님.** 성격 YAML(`persona/`) + 방송 기록 DB(`runtime.db`)에 쌓고, 채팅마다 관련된 것만 꺼내 AI에게 넘기는 방식.
- 코드: `vstreamer/` (파이썬 3.13, 외부 라이브러리는 pyyaml · obsws-python · chess만. HTTP는 urllib).

## 2. 사용자와 일하는 방식 (꼭 지키기)
- 사용자는 **개발자가 아님**. 한국어로, 쉬운 말로, 전문용어는 풀어서 설명. 결과 위주로 짧게.
- **미루는 일은 전부 `나중에_할_일.md`에 날짜와 함께 추가.** "건너뛴 것들 가져와봐" → 그 파일을 보여주고 다음에 뭘 할지 묻기.
- **API 키는 파일에 절대 쓰지 않음.** 환경변수만: `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OBS_WS_PASSWORD`. 키 값은 사용자가 직접 넣음 (Claude가 읽거나 입력하지 않음). `main.py`가 윈도우 사용자 환경변수에서 자동으로 읽어옴(`load_user_env`).
- **가사 원문 · 음원은 저장하지 않음.** 하루의 감상 · 해석만 저장. 방송에서 가사 인용은 짧은 한 구절까지.
- 사용자 개인정보(이메일, 실명, PC 사용자 이름이 든 경로)를 외부 요청이나 공유 문서에 넣지 않기.
- 테스트는 **복사본에서** (진짜 `runtime.db`와 `persona/`를 더럽히지 않게) → `python tests/run_all.py`가 알아서 임시 폴더에 복사해서 돌림.
- 성격 파일 내용(말투, 대사, 설정)은 사용자가 정한 것. 마음대로 바꾸지 말고, 바꿀 땐 먼저 보여주고 확인받기.

## 2-1. 여러 컴퓨터에서 작업 (깃허브 비공개 저장소로 동기화)
- 이 폴더는 깃허브 **비공개 저장소**와 연결돼 있음. 다른 컴퓨터에서도 같은 저장소를 받아서 작업함.
- **작업을 시작할 때** 먼저 `git pull`로 최신 내용 받기. **작업이 끝나면** 사용자에게 물어보고 `git add -A` → `git commit` → `git push`.
  사용자는 "받아와 줘" / "올려 줘"라고 말함. 커밋 메시지는 한국어로 무엇을 바꿨는지 한 줄.
- 올리지 않는 것(`.gitignore`): `runtime.db`(시청자 기록 · 연습 기록), `reports/`, `overlay/`, `__pycache__/`. 키는 원래 파일에 없음.
- 새 컴퓨터 처음 설정: 파이썬 3.13 설치 → `cd vstreamer` → `pip install -r requirements.txt` → 키를 환경변수에 다시 넣기(`setx`) → `python tests/run_all.py`로 확인.

## 3. 하루의 고정 원칙 (사용자가 정함)
- 스스로 AI라고 말하지 않음(여신 컨셉으로 답함). 단, 사람이라고 거짓말하지 않음.
- 디스는 스스로 하지 않음. 디스전 신청은 운영자가 `diss`로 확인한 뒤에만.
- 욕설 · 성적인 채팅은 읽지 않고 무시. 예외: "섹시하다"는 능청스럽게 받음("고마워! 하루가 매력적이긴 해!"). 자해 · 자살 언급은 **무조건** 답하고 109 안내.
- 노래 신청: "연습 중이라 커버해서 유튜브에 올릴게".
- 힙합 얘기엔 처음 온 시청자에게도 신나서 반말. "왜 반말해?" → 존댓말로 귀엽게 설명.
- 하루 본인 연애 질문 → "하루는 팬분들과 연애하는 중인걸요?" (팬네임 정해지면 팬네임으로. `01_identity.yaml`의 `fan_name`)
- 우주 이야기는 관측 · NASA 등으로 밝혀진 사실만. 모르면 "하루가 배워올게!".

## 4. 실행 · 확인
```powershell
cd vstreamer
python main.py chat --test --free     # 무료(Gemini) + 저장 안 함. 성격 확인용. 대화 중 /초기화 · /끝
python main.py chat --test            # Claude(유료)로 저장 없이
python main.py chat                   # 일반 모드: 배우고 저장함
python main.py inspect "채팅"          # 무엇을 떠올리는지 (AI 호출 없음, 0원)
python main.py report --make          # 방송 리포트 + 배운 것 사실 확인(Claude 웹 검색)
python main.py review                 # 어색한 답변 고쳐서 가르치기
python main.py cost                   # API 비용
python tests/run_all.py               # 전체 테스트 (AI 안 부름, 0원) — 코드 고친 뒤 꼭 돌리기
```
- 다른 명령: `teach`, `learn`, `stats`, `songs`, `ideas`, `raps`, `releases`, `listen`, `diss`, `end`. 자세한 건 `vstreamer/README.md`.
- 채팅 연습 명령: `닉네임: 채팅`, `/구독 닉`, `/후원 닉 5,200 메시지`, `/떠올림`, `/초기화`, `/끝`.

## 5. 구조 (vstreamer/)
| 파일 | 하는 일 |
|---|---|
| `config.yaml` | AI 연결(`llm`: Claude sonnet, `free_llm`: Gemini 무료), 방송 중 검색(`live_search`), OBS, 게임 화면 파일, 요금표 |
| `persona/01~07*.yaml` | 정체성 · 원칙 · 주제 · 지식 · 기억 · 응대 예시 · 교훈. `games/`는 퀴즈 문제 |
| `engine/brain.py` | 전체 흐름 `respond()`: 무시 판단 → 게임 → 떠올리기 → 노래/콘텐츠 신청 → 가사 구절 · 랩 비교 검색 → AI 답 → 스스로 점검 → 배울 것 메모 저장. `on_subscribe` · `on_donation` |
| `engine/prompt.py` | 지시문을 **고정부(캐시됨) + 변동부**로 나눠 만듦 (`build_system_parts`) |
| `engine/llm.py` | anthropic / openai_compatible(Gemini · Ollama) / dryrun. 사용량 · 비용 기록 |
| `engine/factcheck.py` | Claude 웹 검색: 사실 확인 · 랩 비교 · 가사 구절 고르기 (일반 질문 검색은 `brain.respond`가 대답할 때 검색 도구를 같이 줘서 모델이 스스로 결정 — `live_search.general`) |
| `engine/rapwriter.py` | 작사: 요청 알아듣기(`parse_rap_request`) + 하루 성격 · 지식 · 기억을 재료로 가사 쓰기. 결과는 DB `raps` 표 |
| `engine/retriever.py` | 채팅 → 관련 항목 떠올리기 (키워드 + 글자 비슷함) |
| `engine/memory_db.py` | SQLite: 시청자 기억, 답변 기록, 신청 목록, 비용. 테스트 모드는 메모리 복사본 |
| `engine/music.py` · `ears.py` | 음반 저장소 · 하루의 감상 / Gemini로 노래 듣기 |
| `engine/games/` | 끝말잇기 · 초성 · 힙합퀴즈 · 밸런스 · 스무고개 · 체스 · 오목 · 바둑 · 장기 |
| `engine/report.py` · `broadcast.py` | 방송 리포트 · 윈도우 알림 / 방종인사 + OBS 끄기 |
| `engine/avatar.py` | 아바타 화면(`auto_rig`)에 표정 · 말하기 보내기. 대답 단어로 표정 고름. 화면이 꺼져 있으면 조용히 건너뜀 (`config.yaml`의 `avatar`) |
| `tests/` | 가짜 서버 · dryrun 테스트 9개 (271개 항목) + `run_all.py` |

## 5-1. 아바타 (`auto_rig/`, 저장소 맨 위 폴더)
- **자체 화면 방식으로 결정 (2026-12-06)**: VTube Studio는 Live2D(.moc3)만 받는데 .moc3는 비공개 형식이라 만들지 않음. 하루는 얼굴 추적이 필요 없으니 자체 화면 + OBS 브라우저 소스로 방송.
- `python auto_rig.py 하루.psd` → 레이어 이름으로 역할 자동 분류(`rules.py`) → `models/<이름>/` → 브라우저 화면(WebGL, `viewer/`). 포트 8765.
- 두뇌 연결: `POST /api/avatar {expression, seconds, audio, hold}` → 열린 화면들에 SSE(`/api/events`)로 전달. 표정: neutral · smile · excited · pout · surprised · sad · shy.
- 필요 라이브러리는 `auto_rig/requirements.txt` (psd-tools, pillow, numpy) — `vstreamer/`와 따로.
- 하루 PSD: PixAI 그림(상반신으로 자름)을 **See-through**(AI 자동 레이어 분리, 저장소 밖 `C:\Users\unhye\AI_tools\see-through`, blockswap 방식만 됨)로 나눔 → `캐릭터_그림/하루_레이어_상반신.psd` → 모델 `하루`. 벌린 입은 `auto_rig.py`가 자동으로 그림. 자세한 건 `auto_rig/README.md`.
- AI가 다시 그린 눈동자 · 장식 → 변환할 때 원본 그림으로 '보이는 부분' 색을 되살림. **작은 부분(눈 · 입 · 장식)과 합친 몸에만** — 머리카락 · 얼굴 같은 큰 레이어에 하면 위에 겹친 머리카락 외곽선이 찍혀서 움직일 때 선만 남음(2026-12-06 실제 문제). 팔 · 목 · 옷은 따로 안 움직이니 한 장으로 합침(경계선 방지). 머리핀 빛은 원본과의 차이로 되살려 핀 레이어에 붙임. PixAI에서 입/눈만 고친 그림은 `--mouth-open` · `--eyes-closed`로 달라진 부분만 오려 넣음.
- 고개 돌리기는 전문 Live2D처럼 '머리 전체를 감싸는 큰 틀 하나': 움직임이 레이어가 아니라 **자리**로 정해짐 → 같은 자리의 얼굴 · 귀 · 머리카락은 똑같이 움직여 안 떨어짐. 얼굴 가운데만 볼록하게 더 밀리고(`HEAD_BULGE`), 눈 · 코 · 입 · 앞머리는 가운데에서만 조금 더(`HEAD_EXTRA`, 가장자리에서 0). `rig.js`의 `headBulge`.
- 머리핀은 밑의 머리카락(`ly.attach`, 그림이 겹치는 정도로 자동 결정)의 흔들림을 그대로 따라감. 하루는 `--pin-on-bangs`로 핀을 앞머리 오른쪽 위로 옮겨 붙임(`pin_on_bangs`, 앞머리 바로 위 순서). 뒷머리 · 옆머리는 눈 높이(`hairRoot`) 아래부터 흔들림.
- 가슴: 몸 레이어의 가슴 자리(얼굴 크기로 어림, `anchors.chest`로 바꿀 수 있음)만 짧은 추 물리로 살짝 출렁임 (윗부분 고정, `bustWeight`).
- 입 립싱크는 단계 그림: 다문 입 → `mouth_half`(조금 벌린 입, `--mouth-half`) → `mouth_open`. 위 단계를 덮어 가며 바꿈. 감은 눈도 윗눈꺼풀이 내려온 뒤 덮음.
- 모음 입(`mouth_i/u/e/o` + `mouth_open`=아, `--mouth-i` 등)이 2개 이상이면 모음 모드: 크기는 `mouthOpen`, 모양은 `vowelNow`. 두뇌가 `text`를 보내면 한글 중성으로 모음 순서(`buildTalkLine`), 소리 · 마이크는 주파수 비율로 어림(`guessVowel`). 모음 그림끼리는 위 그림부터 투명도를 나눠 섞음(`updateVowelAlpha`). 그려 넣은 벌린 입에는 입꼬리 올림을 약하게(세게 하면 V자로 꺾임).
- 화면은 캐릭터가 그려진 곳에 맞추고, 아래가 잘린 상반신은 잘린 선을 화면 맨 아래에 붙임. 모델을 빨리 바꿔도 마지막 것만 올림(`loadToken`).

## 6. 작업할 때 알아둘 것 (막혔던 것들)
- 이 PC의 파이썬: `%LOCALAPPDATA%\Programs\Python\Python313\python.exe` (Bash 도구 PATH엔 없음). 한글 출력 깨지면 `-X utf8`.
- Bash 도구 heredoc 안의 `\\`가 망가짐 → 백슬래시 든 코드 수정은 Edit 도구로.
- YAML: 값이 `'`로 시작하거나 `": "`가 들어가면 깨짐 → `—`로 바꾸기. 고친 뒤 `python main.py stats`로 읽히는지 확인.
- 키워드 떠올리기는 글자 포함 방식 → 안 떠오르면 해당 항목 `keywords` 늘리기 (`inspect`로 확인).
- 최신 Claude 모델은 `temperature`를 받지 않음. Claude 요금 · 모델 정보는 추측하지 말고 claude-api 스킬로 확인.
- Gemini 무료: `gemini-3.8-flash`는 붐벼서 멈춤 → `gemini-3.5-flash-lite` 사용 중. 무료 등급은 대화가 Google 개선에 쓰이니 연습용만.
- 웹 검색 기능(사실 확인 · 랩 비교 · 가사)은 Claude 전용. `--free`에선 "확인 못 함"으로 안전하게 넘어감.

## 7. 지금 상태 (2026-12-05)
- ✅ 성격 질문지 12개 완료, 기능 구현 완료, 테스트 181개 통과, Gemini 무료로 실제 대화 확인.
- ⏳ Claude 키로 실제 확인 못 함 (대답 품질, 캐시, 웹 검색, 비용).
- ⏳ 방송 연결(치지직 채팅, TTS, OBS) 전. 아바타는 자동 리깅 화면(`auto_rig/`) + 두뇌 연결까지 완료 (2026-12-06, 테스트 271개 통과). 하루 PSD도 만들어 화면에서 움직임 확인함 (2026-12-06).
- 다음 작업 순서는 `나중에_할_일.md` 맨 위 "다음에 할 순서" 참고.
