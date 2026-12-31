# 아무거나 (Anything) — 통합 웹 앱 + 공용 서버

**https://amugeona.onrender.com** (Render 무료 플랜 · GitHub `fvde8790-boop/anything`)

아무거나 v2(Windows 데스크톱 앱)와 **같은 두뇌·같은 계정·같은 기억·같은 승인된 가르침**을 쓰는 웹 앱 + 공용 서버예요.
외부 AI API 0%, 남이 학습한 가중치 0% — v2에서 직접 학습한 글자 단위 GPT(`anything.pt`, 2.05M 파라미터, 1,275자)를
**PyTorch 없이 순수 NumPy**로 실행합니다.

## 1. 무엇이 있나

| 영역 | 내용 |
|---|---|
| 화면 | 아무거나 v2와 같은 둥근 라이트 UI(다크 토글), 보라색 `#6d4aff`, 사이드바(`+ 새 대화`, `대화 목록`, `지식 창고`, `기억 창고`, `가르치기`, `설정`, 계정 칩 + 로그아웃), 답변 아래 **4단계 생각 과정** 아코디언, `좋아요`·`고쳐주기`·`복사`, 모바일 390×844 대응 |
| 대화 | v2 `think.py` 그대로: ① 질문 분석 → ② 기억·문맥·지식 검색 → ③ 추론·정리 → ④ 답변 생성. 인사·감정·기억·계산·날짜·위키·이어받기·신경망·말뭉치·솔직한 모름 |
| 영크크 모드 | 기본 ON(ㅋㅋ·ㅎㅎ·ㅠㅠ 초성 리액션 + 발랄한 말투) / OFF(차분한 존댓말, 초성은 표준어로 변환) |
| 개인 데이터(계정별 비공개) | 대화·메시지, 장기 기억(`/기억`, 자동 추출), 설정(영크크·테마·글자 크기·창의성·자동 위키·생각 과정 표시) |
| 공용 데이터(관리자 승인제) | `/가르치기`·`/고쳐`·`좋아요` → **pending 대기열** → 관리자 승인 후 모든 Web·Windows 클라이언트에 공유. 위키백과 지식 캐시(한국어 위키백과 TextExtracts) 공용 |
| 로그인 | ① 로컬 이름+비밀번호(scrypt 해시, 즉시 사용) ② Google OAuth2 ③ Discord OAuth2 (키를 넣으면 켜짐, 없으면 정직하게 "설정 대기 중") |
| 클라이언트 | 웹(브라우저) + Windows 데스크톱 앱용 **Bearer API 토큰** + `/api/shared/sync` 동기화 API |

## 2. 구조

```
anything-web/
  app.py            Flask 앱 (페이지·API·OAuth2·관리자·명령 처리)
  db.py             저장소 (PostgreSQL 우선 · 없으면 SQLite 자동 폴백), 비밀번호 해시
  core/
    brain_np.py     anything.pt → NumPy 추론기 (KV 캐시, v2 model.py와 동일 구조)
    think.py        생각하는 구조 4단계 (v2 그대로)
    knowledge.py    한국어 위키백과 TextExtracts (v2 그대로, 저장만 DB로)
    memory.py       장기 기억 규칙 (v2 그대로, 저장만 DB로)
    common.py       문장 비교 도구 등 (v2 그대로)
    starter.txt     v2 기본 대화 자료 670쌍
    corpus.csv      기본 대화 말뭉치 11,823쌍 (songys/Chatbot_data, MIT)
    data.txt        v2 공용 가르침 35쌍 → 첫 실행 때 승인분으로 시드
    anything_weights.npz   anything.pt 가중치 (float32, 8.2MB)
  static/           index.html · style.css · app.js · icon.svg (v3.1 미니멀 UI + 60fps CSS 애니메이션)
  desktop.py        Windows 데스크톱 v3 런처 — 로컬 서버(127.0.0.1) + Edge/Chrome --app 창(pywebview 있으면 우선) · 하트비트 종료 · 온라인 동기화(오프라인 안전) · v2 자료 이전
  tests/            test_api.py (unittest 34) · test_desktop.py (unittest 4) · e2e.js (puppeteer 138) · e2e_desktop.js (puppeteer 37)
  tools/            export_npz.py (anything.pt → npz) · verify_brain.py (torch 대비 검증)
  requirements.txt · render.yaml · Procfile
  README.md · OAUTH_SETUP.md
```

## 3. 추론 엔진 — PyTorch 대신 순수 NumPy

- `tools/export_npz.py` 가 `work/amugeona/app/anything.pt` 를 `core/anything_weights.npz` 로 옮깁니다(재학습 아님, 가중치 그대로).
- `core/brain_np.py` 는 v2 `model.MiniGPT` 와 같은 계산(글자 임베딩 + 위치 임베딩, 4겹·4머리·DIM 192, LayerNorm, GELU(erf), causal attention, 출력 투영 = tok.weight 공유)을 NumPy로 수행하고, 생성 중에는 KV 캐시로 새 글자 1개만 계산합니다.
- v2 PyTorch와의 실측 비교(`tools/verify_brain.py`): 로짓 최대 차이 **1.9e-05**, `reply(temperature=0)` 6개 질문 **문자열 100% 일치**, `logprob` 차이 3e-08~1.7e-06. CPU 추론 속도는 NumPy가 오히려 5~15배 빠릅니다(질문 1개 답 ~0.03초).
- Render 무료(512MB)에서 서버 전체 RSS **약 60~95MB** (torch를 쓰면 수백 MB + 콜드 스타트 수십 초).

## 4. 저장소 (DB)

- `DATABASE_URL` 이 있으면 **PostgreSQL**(Neon 등, `psycopg2`) — `/healthz` `"store": "postgres"`, `"persistent": true`
- 없으면 **SQLite** (`data/anything.db`, Render 무료 디스크는 임시라 **재배포/슬립 시 초기화될 수 있음**) — `"store": "sqlite"`, `"persistent": false`
- 테이블: `users`, `sessions`, `settings`, `conversations`, `messages`, `memories`, `taught`(상태 pending/approved/rejected), `knowledge`(공용 캐시), `kv`
- 개인 데이터는 전부 `user_id` 조건으로만 조회 → 다른 계정은 목록·읽기·수정·삭제 모두 404/빈 결과.

## 5. API 요약

| 메서드 · 경로 | 설명 |
|---|---|
| `GET /healthz` | 상태, `store`, `engine`, `model`, OAuth/관리자 설정 여부, `rss_mb` |
| `GET /api/config` | 공개 설정(로그인 제공자 활성 여부, 리다이렉트 URI, 기능 목록, 기본 설정) |
| `POST /api/auth/signup` · `/login` · `/logout` · `GET /api/auth/me` | 로컬 계정. 로그인/가입 응답에 데스크톱용 `token`(Bearer, 90일) 포함. 세션 쿠키 `anything_sid`(HttpOnly, SameSite=Lax, 30일) |
| `GET /api/auth/google` · `/callback` | Google OAuth2 (state 서명 쿠키 + 10분 만료) |
| `GET /api/auth/discord` · `/callback` | Discord OAuth2 (동일) |
| `GET/POST /api/settings` | 개인 설정(영크크, 테마, 글자 크기, 창의성, 자동 위키, 생각 과정 표시) |
| `GET/POST /api/conversations`, `GET/PATCH/DELETE /api/conversations/<id>` | 개인 대화 |
| `POST /api/chat` `{text, conv_id?}` | 대화 한 마디 → `ai_message`(text, thinking[4], source, source_kind, intent, topic, extra) |
| `POST /api/messages/<mid>/like` · `/fix` | 좋아요/고쳐주기 → 승인 대기열 제출 + 메시지 갱신 |
| `GET/POST /api/memory`, `PUT/DELETE /api/memory/<id>` | 개인 장기 기억 |
| `GET /api/knowledge`, `POST /api/knowledge/search`, `DELETE /api/knowledge/<title>`(관리자) | 공용 위키 지식 캐시 |
| `GET /api/taught`, `POST /api/teach`, `DELETE /api/taught/<id>` | 내가 올린 가르침(상태 포함) · 승인된 공용 가르침 · 대기 중인 것 내리기 |
| `GET /api/shared/taught?since=`, `/api/shared/knowledge?since=`, `/api/shared/sync?since=` | **데스크톱(Windows) 동기화용** 공용 데이터. `since`(UTC ISO) 이후 변경분 |
| `POST /api/admin/unlock` | `ADMIN_TOKEN` 으로 세션에 관리자 권한 부여 |
| `GET /api/admin/queue?status=`, `POST /api/admin/taught/<id>/approve` · `/reject`, `DELETE /api/admin/taught/<id>`, `GET /api/admin/stats` | 관리자 승인 패널 (비관리자 403) |

### 대화 명령
`/고쳐 바른답`(대기열) · `/좋아`(대기열) · `/가르치기 질문|답`(대기열) · `/검색 주제` · `/지식` · `/자동검색` · `/창의성 0.8` · `/기억` · `/기억해 내용` · `/잊어기억 검색어` · `/도움말`

## 6. 환경변수 (Render → Environment)

| 이름 | 필요성 | 설명 |
|---|---|---|
| `SECRET_KEY` | 권장 | OAuth state 서명용 고정 비밀키(비우면 시작마다 랜덤 → 진행 중이던 OAuth 로그인만 무효) |
| `ADMIN_TOKEN` | 관리자 패널 사용 시 | 관리자 승인 패널 잠금 해제 토큰. 없으면 관리자 패널·승인 API가 잠깁니다(약한 기본값 없음) |
| `ADMIN_EMAILS` | 선택 | 관리자로 지정할 이름·이메일 목록(쉼표). 해당 계정으로 로그인하면 자동 관리자 |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Google 로그인 | [OAUTH_SETUP.md](OAUTH_SETUP.md) |
| `DISCORD_CLIENT_ID` / `DISCORD_CLIENT_SECRET` | Discord 로그인 | [OAUTH_SETUP.md](OAUTH_SETUP.md) |
| `DATABASE_URL` | 영구 저장(권장) | Neon 등 PostgreSQL 연결 문자열(`postgres://` → 자동 변환) |
| `PUBLIC_URL` / `*_REDIRECT_URI` | 선택 | 기본값은 요청 호스트 기준(`https://amugeona.onrender.com/api/auth/<provider>/callback`) |
| `SQLITE_PATH` | 선택 | SQLite 파일 위치(기본 `data/anything.db`) |
| `PORT` | Render 자동 | 서버 포트 |

## 7. 로컬 실행 · 테스트

```bash
pip install -r requirements.txt
python3 app.py                          # http://127.0.0.1:8000 (기본 포트 8000, PORT 로 변경)
python3 tests/test_api.py               # API·격리·OAuth(모의)·승인 흐름·데스크톱 모드 34개
python3 tests/test_desktop.py           # 데스크톱 런처: v2 자료 이전 · 온라인 동기화 · 오프라인 안전 4개
python3 desktop.py --selfcheck          # 임시 DB 로 두뇌·로그인·대화·로컬 가르치기 자가 점검
python3 desktop.py --no-window          # 로컬 데스크톱 서버만 (테스트용)
LD_LIBRARY_PATH=/workspace/work/chromedeps/root/usr/lib/x86_64-linux-gnu \
  /workspace/work/node/bin/node tests/e2e.js   # 헤드리스 Chromium E2E 138개 + 스크린샷
LD_LIBRARY_PATH=/workspace/work/chromedeps/root/usr/lib/x86_64-linux-gnu APPDIR="$PWD" \
  /workspace/work/node/bin/node tests/e2e_desktop.js   # 데스크톱 로컬 서버 + 애니메이션 UI E2E 37개
```
E2E는 서버를 직접 띄우고(임시 SQLite + `ADMIN_TOKEN` + 위키 고정 문서) 데스크톱 1280×800·모바일 390×844 화면,
`downloads/anything_web_{login,chat,settings,admin,mobile_chat,mobile_settings,mobile_login}.png` 와
ChatGPT형 미니멀 UI 캡처 `downloads/anything_web_v31_{desktop,mobile}_chat.png` 를 저장합니다.
데스크톱 E2E는 `desktop.py` 로컬 서버를 띄워 `downloads/amugeona_v3_{desktop_animated,mobile_animated,desktop_settings}.png` 를 저장합니다.

### UI 메모 (v3.1 미니멀 채팅)
- 색은 그대로: 라이트 `#f4f3fb`/흰 카드 · 보라 `#6d4aff` · 다크 모드 토글.
- AI 답변은 말풍선·아바타 없이 페이지 배경 위 플레인 텍스트(줄간격 1.65). 아래에 아이콘 액션 행(복사·좋아요·고쳐주기·생각 과정).
- 사용자 메시지만 오른쪽 22px 라운드 보라 말풍선.
- 상단: 원형 메뉴 버튼 + 플로팅 pill(새 대화 · ⋯ 빠른 메뉴: 지식·기억·가르치기·설정·관리자·테마). 제목·부제·뱃지는 채팅에서 숨기고 설정·관리자 화면에서만 표시.
- 하단: 28px 라운드 플로팅 pill 입력창(placeholder `아무거나에게 물어보세요`) + 원형 보내기 버튼, iPhone safe-area 패딩.
- **모션(60fps · GPU 합성)**: `transform`·`opacity`·`grid-template-rows` 만 사용해 깜빡임 없이 부드럽게.
  - 새 메시지 등장 `msgIn`(.22s `cubic-bezier(.22,1,.36,1)`, opacity 0→1 + translateY 8px→0) — 방금 온 메시지에만 `.msg.enter`
  - 응답 대기 타이핑 점 3개 `dotBounce`(보라·핑크·노랑, 1.05s)
  - 생각 과정 아코디언 `grid-template-rows 1fr↔0fr` + opacity(.28s) — DOM 재렌더 없이 클래스만 토글
  - 버튼 마이크로 모션(`scale(.96)`/hover `scale(1.06)`, `cubic-bezier(.34,1.56,.64,1)`), 모달 `modalIn`+`fadeIn`, 빠른 메뉴 `menuIn`, 토스트 `toastIn`+`.out`, 모바일 드로어·데스크톱 사이드바 폭 슬라이드
  - `@media (prefers-reduced-motion: reduce)` 에서 모든 애니메이션·전환을 즉시(0.001s)로 존중

## 8. Windows 데스크톱 앱(v3) — 웹 엔진 UI · 무깜빡임 · 애니메이션

- `desktop.py` 가 이 저장소 그대로(Flask + NumPy 두뇌 + static/)를 설치 폴더에 복사해 로컬 서버(127.0.0.1 빈 포트)로 띄우고,
  **pywebview → Edge/Chrome `--app=` 전용 창 → 기본 브라우저** 순서로 네이티브처럼 보이는 앱 창을 엽니다. tkinter 없음.
- 데이터: 설치 폴더의 `data/anything.db` (SQLite) · `data/desktop_secret.txt` · `data/window-profile/`(Edge 앱 창 전용 프로필).
- 종료: 화면이 5초마다 `POST /api/desktop/heartbeat`(X-Desktop: 1) → 22초 동안 없으면 로컬 서버가 스스로 내려갑니다. 창을 닫으면 `pagehide` 비콘(`/api/desktop/bye`) → ~4초 뒤 종료. Edge/Chrome 앱 창 프로세스가 끝나도 즉시 종료.
- 데스크톱 모드(`DESKTOP=1`): 승인 없이 가르치기 즉시 반영, 로컬 계정 = 관리자, 로그인 화면에서 OAuth 숨김, 설정에 "데스크톱 앱" 카드(온라인/오프라인 · 마지막 동기화 · 새 버전 여부 · 공용 동기화 버튼).
- v2 자료 이전(처음 한 번, 원본 유지): `accounts/users.json`+계정별 `memory.json`/`settings.json`/`chats.json`, `knowledge.json`, `data.txt` → 로컬 DB. v2 와 같은 scrypt 비밀번호 해시라 이름·비밀번호 그대로 로그인됩니다.
- 온라인 동기화: `GET /healthz` + `GET /api/shared/sync` 를 시작 2.5초 뒤와 15분마다 조용히 시도하고, 실패하면 오프라인으로 로컬 DB 만 사용합니다.
- 데스크톱 전용 API(런처가 붙임): `GET /api/desktop/status`, `POST /api/desktop/sync`, `POST /api/desktop/heartbeat`, `POST /api/desktop/bye`, `POST /api/desktop/shutdown`(X-Desktop-Token, 테스트용).
- 웹 로그인은 그대로: `POST /api/auth/login` 의 `token` 으로 `Authorization: Bearer <token>` 도 가능.
- 웹(공용 서버)은 여전히 관리자 승인제: `POST /api/teach` → `status: "pending"`.

## 9. 알려진 한계

- Render 무료: 15분 미사용 시 슬립(첫 접속 ~30초), 512MB. `DATABASE_URL` 미설정 시 SQLite는 재배포 때 초기화될 수 있음.
- 위키백과는 요청이 몰리면 429를 줄 수 있음 → 그때는 저장된 지식만 쓰고 "지금 인터넷에 연결하지 못했어요"라고 솔직하게 답합니다(한 번 배운 문서는 DB에 남아 오프라인 답변).
- 웹에서는 다시 학습(40회)을 돌리지 않습니다(무료 서버 CPU/시간 제한). 데스크톱 앱에서 그대로 사용.
- Google·Discord OAuth는 해당 키를 Render에 넣기 전까지 `googleLoginEnabled:false` / `discordLoginEnabled:false` 로 표시되며, 버튼을 누르면 안내만 뜹니다.
