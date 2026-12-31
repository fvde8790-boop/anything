# 아무거나 — Google · Discord 로그인 켜기 (OAuth2 설정)

로컬 이름+비밀번호 로그인은 **키 없이 바로** 동작합니다. Google·Discord 로그인은 아래 키를 Render 환경변수에 넣으면
자동으로 켜집니다(코드 수정 불필요). 키가 없으면 서버는 `googleLoginEnabled:false` / `discordLoginEnabled:false` 로
정직하게 표시하고, 로그인 버튼을 누르면 "설정 대기 중" 안내만 보여줍니다(절대 가짜 성공을 만들지 않음).

## 리디렉트 URI (정확히 이 주소)

| 제공자 | 승인된 리디렉트 URI | 환경변수 |
|---|---|---|
| Google | `https://anything.onrender.com/api/auth/google/callback` | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` |
| Discord | `https://anything.onrender.com/api/auth/discord/callback` | `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET` |

- 서버가 실제로 쓰는 주소는 `GET https://anything.onrender.com/api/config` 의 `googleRedirectUri` / `discordRedirectUri` 에서 확인할 수 있습니다.
- 다른 도메인을 쓰면 `GOOGLE_REDIRECT_URI` / `DISCORD_REDIRECT_URI`(또는 `PUBLIC_URL`) 로 덮어쓸 수 있습니다.
- `X-Forwarded-Proto: https`(Render 프록시)를 인식하므로 `https://` 로 자동 계산됩니다.

## 1. Google OAuth2 (무료)

1. <https://console.cloud.google.com/> → 프로젝트 만들기(또는 선택).
2. **API 및 서비스 → OAuth 동의 화면**
   - User Type: **외부(External)** → 앱 이름 `아무거나`, 지원 이메일 본인 이메일, 개발자 연락처 이메일.
   - 범위(scopes): `openid`, `email`, `profile` (기본값 그대로).
   - 테스트 중이면 **테스트 사용자**에 로그인할 Google 계정을 추가.
3. **API 및 서비스 → 사용자 인증 정보 → 사용자 인증 정보 만들기 → OAuth 클라이언트 ID**
   - 애플리케이션 유형: **웹 애플리케이션**
   - 승인된 JavaScript 원본: `https://anything.onrender.com`
   - **승인된 리디렉트 URI**: `https://anything.onrender.com/api/auth/google/callback`
4. 발급된 **클라이언트 ID**와 **클라이언트 보안 비밀**을 Render에 넣기:

```
GOOGLE_CLIENT_ID=xxxxx.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-xxxxx
```

5. (권장) `SECRET_KEY` 도 함께 넣기(임의의 긴 문자열, 예: 32바이트 랜덤).

## 2. Discord OAuth2 (무료)

1. <https://discord.com/developers/applications> → **New Application** → 이름 `아무거나`.
2. 왼쪽 **OAuth2**
   - **CLIENT ID** 복사 → `DISCORD_CLIENT_ID`
   - **CLIENT SECRET** → Reset Secret 후 복사 → `DISCORD_CLIENT_SECRET`
   - **REDIRECTS** → Add Redirect → `https://anything.onrender.com/api/auth/discord/callback` → Save Changes
   - Scopes는 서버가 요청 시 `identify email` 을 직접 보냅니다(별도 설정 불필요).
3. Render 환경변수:

```
DISCORD_CLIENT_ID=123456789012345678
DISCORD_CLIENT_SECRET=xxxxxxxxxxxxxxxx
```

## 3. Render에 넣는 방법

Render 대시보드 → `anything` 서비스 → **Environment** → Add Environment Variable → 위 키/값 입력 → **Save Changes**
(자동 재배포). 또는 `render.yaml` 의 주석 처리된 `envVars` 를 풀고 Blueprint로 배포.

## 4. 켜졌는지 확인 (라이브)

```bash
curl -s https://anything.onrender.com/healthz
#   → "googleLogin": true, "discordLogin": true

curl -s https://anything.onrender.com/api/config
#   → "googleLoginEnabled": true, "discordLoginEnabled": true,
#     "googleRedirectUri": "https://anything.onrender.com/api/auth/google/callback",
#     "discordRedirectUri": "https://anything.onrender.com/api/auth/discord/callback"

curl -s -o /dev/null -w "%{http_code} %{redirect_url}\n" https://anything.onrender.com/api/auth/google
#   → 302 https://accounts.google.com/o/oauth2/v2/auth?client_id=...&state=...
curl -s -o /dev/null -w "%{http_code} %{redirect_url}\n" https://anything.onrender.com/api/auth/discord
#   → 302 https://discord.com/oauth2/authorize?client_id=...&state=...
```

키가 **없을 때**의 정직한 동작(지금 라이브 상태):

| 요청 | 응답 |
|---|---|
| `GET /api/auth/google` | `302 /?auth_error=google_not_configured` |
| `GET /api/auth/google?format=json` | `503 {"ok":false,"error":"google_not_configured","message":"GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET 환경변수가 설정되지 않았어요."}` |
| `GET /api/auth/discord` | `302 /?auth_error=discord_not_configured` |
| `GET /api/auth/discord?format=json` | `503 {"ok":false,"error":"discord_not_configured",...}` |

## 5. 로그인 흐름 (보안)

1. `GET /api/auth/<provider>`: 10분 만료 **서명 state**(`HMAC-SHA256(SECRET_KEY)` + 타임스탬프 + 난수)를 만들어
   `anything_oauth_<provider>` HttpOnly·SameSite=Lax 쿠키(Path=`/api/auth/<provider>`)에 넣고 제공자 승인 페이지로 302.
2. 제공자 콜백 `GET /api/auth/<provider>/callback?code&state`:
   - 쿠키의 서명·만료(600초)·state 일치를 **타이밍 세이프 비교**로 확인 → 실패 시 `/?auth_error=<provider>_state_mismatch` (토큰 교환 안 함)
   - `error=access_denied` → `/?auth_error=<provider>_denied`
   - `code` → 토큰 엔드포인트에서 교환 → 프로필 조회
     - Google: `https://oauth2.googleapis.com/token` → `https://www.googleapis.com/oauth2/v3/userinfo` (`sub` → `google:<sub>`)
     - Discord: `https://discord.com/api/oauth2/token` → `https://discord.com/api/users/@me` (`id` → `discord:<id>`, 아바타 URL 생성)
   - 사용자 생성/갱신 → **로컬 계정과 같은 세션 쿠키(`anything_sid`)** 발급 → `/?auth=<provider>_ok` 로 302. state 쿠키 삭제.
3. 화면은 `?auth=...` / `?auth_error=...` 를 토스트로 보여주고 주소창에서 지웁니다.
4. 같은 제공자 계정으로 다시 로그인하면 **같은 user id** 로 이어집니다. 대화·기억·설정은 그 계정에만 저장됩니다.

## 6. 문제 해결

| 증상 | 원인 · 해결 |
|---|---|
| 버튼에 "설정 대기 중" | Render 환경변수 미설정 → 위 표의 키를 넣고 재배포 |
| 구글 `redirect_uri_mismatch` | Google 콘솔의 승인된 리디렉트 URI가 `https://anything.onrender.com/api/auth/google/callback` 와 글자 하나까지 같은지 확인(끝 슬래시 금지) |
| 디스코드 `invalid_redirect_uri` | Discord OAuth2 → Redirects 에 `https://anything.onrender.com/api/auth/discord/callback` 추가·저장 확인 |
| `auth_error=..._state_mismatch` | 로그인 창을 10분 이상 열어 두었거나 쿠키가 차단됨 → 다시 시도 |
| 로그인 후 자꾸 풀림 | `SECRET_KEY` 미설정으로 서버 재시작 시 state 키 변경(세션 자체는 DB라 유지) → `SECRET_KEY` 고정 권장. `DATABASE_URL` 미설정 시 재배포 때 SQLite 초기화 가능 |
| 이미 로컬 계정으로 로그인한 상태 | 설정 → 계정의 Google/Discord 버튼은 해당 제공자 계정으로 새로 로그인(계정 전환)합니다 |
