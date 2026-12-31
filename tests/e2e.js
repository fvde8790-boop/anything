/* 아무거나 웹 E2E (헤드리스 Chromium + puppeteer) — 서버를 직접 띄워 실제 화면·흐름을 검사합니다.
 * 실행: /workspace/work/node/bin/node tests/e2e.js
 * 스크린샷: /workspace/downloads/anything_web_{login,chat,settings,admin,mobile_chat,mobile_login}.png
 */
const path = require('path');
const fs = require('fs');
const os = require('os');
const { spawn } = require('child_process');
const puppeteer = require('/workspace/work/deps/node_modules/puppeteer');

const ROOT = path.resolve(__dirname, '..');
const DOWNLOADS = '/workspace/downloads';
const ADMIN_TOKEN = 'e2e-admin-token-7777';
const PORT = 8231;
const BASE = `http://127.0.0.1:${PORT}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let pass = 0, fail = 0; const failures = []; const consoleErrors = [];
function ok(cond, name, extra) {
  if (cond) { pass++; console.log('  ✓ ' + name); }
  else { fail++; failures.push(name + (extra ? ' — ' + extra : '')); console.log('  ✗ ' + name + (extra ? ' — ' + extra : '')); }
}

async function startServer() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'anything-e2e-'));
  // E2E 는 실제 위키백과 대신 고정 문서로 검증 (실제 위키백과 연결은 tests/test_api.py · 라이브 확인에서 따로 검증)
  const fixtureFile = path.join(tmp, 'wiki_fixture.json');
  fs.writeFileSync(fixtureFile, JSON.stringify({
    '한글': {
      title: '한글', fetched: '2026-12-31 10:00',
      text: '한글은 한국어의 공식 표기 문자이며 세종대왕이 한국어를 표기하기 위하여 1443년 창제한 《훈민정음》을 20세기 초반부터 달리 이르는 명칭이다. ‘한글’이란 이름은 주시경 등 국어연구학회 회원들이 지은 것으로 알려져 있다.',
      full: '한글은 한국어의 공식 표기 문자이며 세종대왕이 한국어를 표기하기 위하여 1443년 창제한 《훈민정음》을 20세기 초반부터 달리 이르는 명칭이다. ‘한글’이란 이름은 주시경 등 국어연구학회 회원들이 지은 것으로 알려져 있다. 《훈민정음》의 별칭은 여럿인데, 한글 외에도 정음(正音), 언문(諺文), 반절(反切) 등이 있다.',
      url: 'https://ko.wikipedia.org/wiki/%ED%95%9C%EA%B8%80',
    },
    '고양이': {
      title: '고양이', fetched: '2026-12-31 10:00',
      text: '고양이(학명: Felis catus)는 식육목 고양이과에 속하는 소형 포유류이다. 집고양이는 가축화된 지 오래되어 전 세계에서 반려동물로 길러진다.',
      full: '고양이(학명: Felis catus)는 식육목 고양이과에 속하는 소형 포유류이다. 집고양이는 가축화된 지 오래되어 전 세계에서 반려동물로 길러진다. 야생종은 들고양이라고 부른다.',
      url: 'https://ko.wikipedia.org/wiki/%EA%B3%A0%EC%96%91%EC%9D%B4',
    },
  }, null, 1));
  const env = Object.assign({}, process.env, {
    SQLITE_PATH: path.join(tmp, 'e2e.db'), ADMIN_TOKEN, PORT: String(PORT), WIKI_FIXTURE_FILE: fixtureFile,
  });
  delete env.DATABASE_URL; delete env.GOOGLE_CLIENT_ID; delete env.GOOGLE_CLIENT_SECRET;
  delete env.DISCORD_CLIENT_ID; delete env.DISCORD_CLIENT_SECRET;
  const child = spawn('python3', ['app.py'], { cwd: ROOT, env, stdio: ['ignore', 'pipe', 'pipe'] });
  child.stdout.on('data', () => {});
  child.stderr.on('data', (d) => { const s = String(d); if (!/HTTP\/1\.1/.test(s)) process.stderr.write('[server] ' + s); });
  for (let i = 0; i < 80; i++) {
    try {
      const r = await fetch(BASE + '/healthz');
      if (r.ok) return { child, tmp };
    } catch (e) { /* not ready */ }
    await sleep(250);
  }
  throw new Error('server did not start');
}

(async () => {
  fs.mkdirSync(DOWNLOADS, { recursive: true });
  const { child, tmp } = await startServer();
  const br = await puppeteer.launch({
    headless: 'new', protocolTimeout: 300000,
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--font-render-hinting=none'],
  });
  const page = await br.newPage();
  page.on('pageerror', (e) => consoleErrors.push('pageerror: ' + e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource.* (401|403)\b/.test(m.text())) consoleErrors.push('console: ' + m.text()); });

  const $text = (sel) => page.$eval(sel, (el) => el.innerText.trim()).catch(() => '');
  const $exists = async (sel) => !!(await page.$(sel));
  const click = async (sel) => { await page.waitForSelector(sel, { visible: true, timeout: 15000 }); await page.click(sel); };
  const waitText = (sel, needle, timeout = 20000) => page.waitForFunction(
    (s, n) => { const el = document.querySelector(s); return el && el.innerText.includes(n); }, { timeout }, sel, needle);
  const toastText = () => page.evaluate(() => Array.from(document.querySelectorAll('#toasts .toast')).map((t) => t.textContent).join(' | '));
  const clearToasts = () => page.evaluate(() => { const t = document.querySelector('#toasts'); if (t) t.innerHTML = ''; });
  const gotoChat = async () => { if (await page.$('#conv-list .conv-item')) await click('#conv-list .conv-item'); else await click('#btn-new'); await sleep(600); };
  const apiGet = (p) => page.evaluate(async (u) => { const r = await fetch(u, { credentials: 'same-origin' }); return { status: r.status, body: await r.json().catch(() => ({})) }; }, p);

  try {
    // ============================================================ 1. 로그인 화면 (1280×800)
    console.log('\n[1] 로그인 화면');
    await page.setViewport({ width: 1280, height: 800, deviceScaleFactor: 1 });
    await page.goto(BASE + '/', { waitUntil: 'networkidle0', timeout: 60000 });
    await page.waitForSelector('#login:not(.hidden)', { timeout: 15000 });
    ok((await $text('#login-title')) === '다시 만나서 반가워요', '로그인 제목 표시');
    ok((await $text('.login-left h1')) === '아무거나', '왼쪽 로고 "아무거나"');
    ok((await $exists('#btn-google')) && (await $exists('#btn-discord')), 'Google·Discord 로그인 버튼 존재');
    ok(await page.$eval('#google-soon', (el) => !el.classList.contains('hidden')), 'Google "설정 대기 중" 뱃지 (키 미설정 정직 표시)');
    ok(await page.$eval('#discord-soon', (el) => !el.classList.contains('hidden')), 'Discord "설정 대기 중" 뱃지');
    const ghint = await $text('#google-hint');
    ok(ghint.includes('GOOGLE_CLIENT_ID'), 'Google 미설정 안내 문구에 환경변수 이름', ghint);
    const bgBtn = await page.$eval('#btn-auth', (el) => getComputedStyle(el).backgroundColor);
    ok(bgBtn === 'rgb(109, 74, 255)', '로그인 버튼 보라색(#6d4aff)', bgBtn);
    await clearToasts(); await sleep(60);
    await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_login.png') });
    // 미설정 OAuth 클릭 → 토스트 안내, 페이지 이동 없음
    await click('#btn-google'); await sleep(300);
    ok((await toastText()).includes('설정 대기 중') || (await toastText()).includes('GOOGLE_CLIENT_ID'), 'Google 미설정 클릭 → 안내 토스트');
    ok(await page.$eval('#toasts .toast', (el) => getComputedStyle(el).animationName === 'toastIn'), '토스트 페이드+스케일 등장 애니메이션(toastIn)');
    ok(page.url().startsWith(BASE + '/') && !page.url().includes('/api/auth/'), 'Google 미설정 클릭 → 페이지 이동 없음');
    await sleep(3300);

    // ============================================================ 2. 회원가입 → 앱 진입
    console.log('\n[2] 회원가입·앱 진입');
    await click('#btn-mode');
    ok((await $text('#login-title')).includes('처음 뵙겠'), '회원가입 모드 전환');
    await page.type('#in-name', '패이드');
    await page.type('#in-pw', 'e2e-pw-1234');
    await page.type('#in-pw2', 'e2e-pw-1234');
    await click('#btn-auth');
    await page.waitForSelector('#app:not(.hidden)', { timeout: 15000 });
    await sleep(500);
    ok((await $text('#account-chip .nm')) === '패이드', '계정 칩에 이름 "패이드"');
    ok((await $text('#account-chip .sub')).includes('로컬 계정'), '계정 칩 "로컬 계정" 표시');
    ok((await $text('.brand h1')) === '아무거나', '사이드바 로고 "아무거나"');
    ok((await $text('.new-chat')).includes('새 대화'), '사이드바 "+ 새 대화"');
    const navLabels = await page.$$eval('#nav .nav-item', (els) => els.map((e) => e.innerText.trim()));
    ok(['지식 창고', '기억 창고', '가르치기', '설정'].every((x) => navLabels.some((n) => n.includes(x))), '사이드바 메뉴 4종', navLabels.join(','));
    ok(navLabels.some((n) => n.includes('관리자')), 'ADMIN_TOKEN 설정 시 관리자 메뉴 표시');
    ok(await $exists('.empty-chat'), '빈 대화 환영 화면');
    ok(await page.$eval('#btn-menu', (el) => getComputedStyle(el).display !== 'none'), '데스크톱 상단 원형 메뉴 버튼 표시');
    ok(await $exists('#btn-new-top') && await $exists('#btn-quick'), '상단 플로팅 pill: 새 대화·빠른 메뉴');
    ok(await page.$eval('#top-pill', (el) => parseInt(getComputedStyle(el).borderRadius, 10) >= 99), '상단 컨트롤 pill 라운드');
    // 데스크톱 메뉴 버튼 → 사이드바 접기/펼치기 (display:none 대신 폭을 부드럽게 줄이는 슬라이드)
    await click('#btn-menu'); await sleep(420);
    ok(await page.$eval('#sidebar', (el) => { const s = getComputedStyle(el); return s.width === '0px' && s.transitionProperty.includes('width') && s.opacity === '0'; }), '데스크톱 메뉴 버튼 → 사이드바 부드럽게 접기(width 전환 · 폭 0)');
    await click('#btn-menu'); await sleep(420);
    ok(await page.$eval('#sidebar', (el) => el.getBoundingClientRect().width > 200 && getComputedStyle(el).display !== 'none'), '데스크톱 메뉴 버튼 → 사이드바 펼치기');

    // ============================================================ 2b. 애니메이션 자산 (60fps CSS 모션)
    console.log('\n[2b] 애니메이션 자산');
    const kf = await page.evaluate(() => { const out = []; for (const sh of document.styleSheets) { let rules; try { rules = sh.cssRules; } catch (e) { continue; } for (const r of rules) if (r.type === CSSRule.KEYFRAMES_RULE) out.push(r.name); } return out; });
    ok(['msgIn', 'dotBounce', 'menuIn', 'modalIn', 'fadeIn', 'toastIn'].every((n) => kf.includes(n)), '핵심 @keyframes 6종 존재(msgIn·dotBounce·menuIn·modalIn·fadeIn·toastIn)', kf.join(','));
    const rm = await page.evaluate(() => { for (const sh of document.styleSheets) { try { for (const r of sh.cssRules) if (r.type === CSSRule.MEDIA_RULE && (r.conditionText || '').includes('prefers-reduced-motion: reduce')) return r.cssText; } catch (e) { /* skip */ } } return ''; });
    ok(rm.includes('animation-duration') && rm.includes('transition-duration'), 'prefers-reduced-motion: reduce 규칙 존재');
    // 타이핑 점 관찰자 설치 (응답이 빨리 와도 놓치지 않게 DOM 변화를 기록)
    await page.evaluate(() => { window.__anim = { typing: null, typingAnim: '', typingDots: 0 }; const mo = new MutationObserver(() => { const dots = document.querySelectorAll('#typing .typing-dots i'); if (dots.length && !window.__anim.typing) { window.__anim.typing = true; window.__anim.typingDots = dots.length; window.__anim.typingAnim = getComputedStyle(dots[0]).animationName; } }); mo.observe(document.body, { childList: true, subtree: true }); });

    // ============================================================ 3. 채팅 + 생각 과정 4단계 아코디언
    console.log('\n[3] 채팅·생각 과정');
    await page.type('#chat-input', '한글이 뭐야?');
    await click('#chat-send');
    let typingInfo = null;
    for (let i = 0; i < 60 && !typingInfo; i++) { typingInfo = await page.evaluate(() => (window.__anim && window.__anim.typing ? Object.assign({}, window.__anim) : null)); if (!typingInfo) await sleep(50); }
    ok(!!typingInfo && typingInfo.typingDots === 3 && typingInfo.typingAnim === 'dotBounce', '응답 대기 중 점 3개 바운스 타이핑 표시(dotBounce)', JSON.stringify(typingInfo));
    await page.waitForFunction(() => document.querySelectorAll('.msg.ai .bubble').length >= 1 && !document.querySelector('#typing'), { timeout: 30000 });
    const entrance = await page.$$eval('.msg.enter', (els) => els.map((e) => { const s = getComputedStyle(e); return { role: e.classList.contains('user') ? 'user' : 'ai', anim: s.animationName, dur: s.animationDuration, ease: s.animationTimingFunction }; }));
    ok(entrance.length >= 2 && entrance.every((e) => e.anim === 'msgIn' && e.dur === '0.22s') && entrance.some((e) => e.role === 'ai') && entrance.some((e) => e.role === 'user'), '새 메시지 페이드+슬라이드 등장(msgIn · 220ms · 사용자+AI)', JSON.stringify(entrance));
    ok(entrance.some((e) => e.ease.includes('cubic-bezier(0.22, 1, 0.36, 1)')), '메시지 등장 이징 cubic-bezier(.22,1,.36,1)', entrance[0] && entrance[0].ease);
    await sleep(300);
    const aiText = await $text('.msg.ai .bubble');
    ok(aiText.includes('한글') && aiText.includes('훈민정음'), '위키백과 요약 답변', aiText.slice(0, 40));
    ok(aiText.includes('출처: 위키백과'), '답변에 위키백과 출처');
    ok(!(await $exists('.msg.ai .ai-ava')) && !(await $exists('.msg.ai .ai-head')), 'AI 답변에 아바타·헤더 박스 없음');
    const toggleLabel = await page.$eval('.think-toggle', (el) => el.getAttribute('aria-label') || '');
    ok(toggleLabel.includes('생각 과정 접기') && toggleLabel.includes('4단계'), '생각 과정 아코디언 열림 라벨(aria-label)', toggleLabel);
    ok(await page.$eval('.think-box', (el) => !el.classList.contains('collapsed') && el.offsetHeight > 40), '생각 과정 박스 펼쳐진 상태(최신 답변)');
    const rows = await page.$$eval('.think-box .think-row', (els) => els.map((e) => ({ k: e.querySelector('.k').innerText.trim(), v: e.querySelector('.v').innerText.trim() })));
    ok(rows.length === 4, '생각 과정 4단계 행', String(rows.length));
    ok(rows.map((r) => r.k.split(' ')[0]).join('') === '①②③④', '단계 아이콘 ①②③④', rows.map((r) => r.k).join(' / '));
    ok(rows.every((r) => r.v.length > 3), '4단계 모두 설명이 채워짐', JSON.stringify(rows));
    ok((await $text('.think-box h4')) === '생각 과정', '아코디언 제목 "생각 과정"');
    ok(await page.$eval('.think-box', (el) => { const s = getComputedStyle(el); return s.transitionProperty.includes('grid-template-rows') && s.transitionDuration.includes('0.28s'); }), '생각 과정 아코디언 부드러운 높이 전환(grid-template-rows · 0.28s)');
    const micro = await page.evaluate(() => { const pick = (sel) => { const el = document.querySelector(sel); return el ? getComputedStyle(el).transitionProperty : null; }; return { pill: pick('#btn-quick'), act: pick('.msg.ai .act'), send: pick('#chat-send'), round: pick('#btn-menu') }; });
    ok(['pill', 'act', 'send', 'round'].every((k) => micro[k] && micro[k].includes('transform')), '플로팅 pill·액션·전송·메뉴 버튼 마이크로 모션(transform 전환)', JSON.stringify(micro));
    const acts = await page.$$eval('.msg.ai .actions .act', (els) => els.map((e) => ({ label: e.getAttribute('aria-label') || '', svg: !!e.querySelector('svg') })));
    ok(acts.length === 4 && acts.every((a) => a.svg) && acts.some((a) => a.label.includes('복사')) && acts.some((a) => a.label.includes('좋아요')) && acts.some((a) => a.label.includes('고쳐주기')) && acts.some((a) => a.label.includes('생각 과정')), '답변 아래 아이콘 액션 행(복사·좋아요·고쳐주기·생각 과정)', JSON.stringify(acts));
    const uiTheme = await page.evaluate(() => document.documentElement.dataset.theme);
    ok(uiTheme === 'light', '기본 라이트 모드');
    const aiStyle = await page.$eval('.msg.ai .bubble', (el) => { const s = getComputedStyle(el); return { bg: s.backgroundColor, bw: s.borderTopWidth, lh: s.lineHeight }; });
    ok(aiStyle.bg === 'rgba(0, 0, 0, 0)' && aiStyle.bw === '0px', 'AI 답변은 테두리·배경 없는 플레인 텍스트', JSON.stringify(aiStyle));
    const userStyle = await page.$eval('.msg.user .bubble', (el) => { const s = getComputedStyle(el); return { bg: s.backgroundColor, radius: s.borderTopLeftRadius, br: s.borderBottomRightRadius }; });
    ok(userStyle.bg === 'rgb(109, 74, 255)', '사용자 말풍선 보라색(#6d4aff 유지)', userStyle.bg);
    ok(userStyle.radius === '22px' && userStyle.br === '22px', '사용자 말풍선 라운드 22px', userStyle.radius);
    const radius = await page.$eval('.composer', (el) => getComputedStyle(el).borderRadius);
    ok(parseInt(radius, 10) >= 26, '입력창 둥근 pill 모양(28px)', radius);
    const ph = await page.$eval('#chat-input', (el) => el.placeholder);
    ok(ph === '아무거나에게 물어보세요', '입력창 플레이스홀더 "아무거나에게 물어보세요"', ph);
    ok(await page.$eval('#chat-send', (el) => !!el.querySelector('svg') && Math.abs(el.getBoundingClientRect().width - el.getBoundingClientRect().height) < 1), '보내기 버튼 원형 아이콘');
    ok(await page.$eval('.topbar-title', (el) => getComputedStyle(el).display === 'none'), '채팅 화면 제목·부제 숨김(미니멀)');
    ok(await page.$eval('.badges', (el) => getComputedStyle(el).display === 'none'), '채팅 화면 뱃지 숨김(미니멀)');
    await clearToasts(); await sleep(60);
    await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_chat.png') });
    await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_v31_desktop_chat.png') });

    // 상단 ⋯ 빠른 메뉴
    await click('#btn-quick'); await sleep(150);
    ok(await page.$eval('#quick-menu', (el) => !el.classList.contains('hidden')), '⋯ 클릭 → 빠른 메뉴 열림');
    ok(await page.$eval('#quick-menu', (el) => getComputedStyle(el).animationName === 'menuIn'), '빠른 메뉴 페이드+스케일 등장(menuIn)');
    const qItems = await page.$$eval('#quick-menu .quick-item', (els) => els.map((e) => e.innerText.trim()));
    ok(['지식 창고', '기억 창고', '가르치기', '설정', '관리자'].every((x) => qItems.some((n) => n.includes(x))) && qItems.some((n) => n.includes('다크 모드로')), '빠른 메뉴 항목(지식·기억·가르치기·설정·관리자·테마)', qItems.join(','));
    await page.keyboard.press('Escape'); await sleep(150);
    ok(await page.$eval('#quick-menu', (el) => el.classList.contains('hidden')), 'Esc → 빠른 메뉴 닫힘');

    // 아코디언 접기/펼치기 (높이가 부드럽게 0으로 줄어듦)
    await click('.think-toggle'); await sleep(420);
    ok(await page.$eval('.think-box', (el) => el.classList.contains('collapsed') && el.offsetHeight <= 2 && getComputedStyle(el).opacity === '0'), '생각 과정 접기 동작(부드럽게 접혀 높이 0)');
    ok((await page.$eval('.think-toggle', (el) => el.getAttribute('aria-label') || '')).includes('펼치기'), '접힘 라벨 "생각 과정 펼치기"');
    await click('.think-toggle'); await sleep(420);
    ok(await page.$eval('.think-box', (el) => !el.classList.contains('collapsed') && el.offsetHeight > 40 && getComputedStyle(el).opacity === '1'), '생각 과정 다시 펼치기(부드럽게 펼쳐짐)');

    // 고쳐주기 모달: 페이드+스케일 등장
    await click('.msg.ai .act[data-act="fix"]'); await sleep(80);
    const mAnim = await page.evaluate(() => { const m = document.querySelector('#modal-root .modal'); const b = document.querySelector('#modal-root .modal-bg'); return m && b ? { modal: getComputedStyle(m).animationName, bg: getComputedStyle(b).animationName } : null; });
    ok(mAnim && mAnim.modal === 'modalIn' && mAnim.bg === 'fadeIn', '모달 페이드+스케일 등장(modalIn · fadeIn)', JSON.stringify(mAnim));
    await click('#modal-root [data-close]'); await sleep(80);
    ok(!(await $exists('#modal-root .modal')), '모달 취소 닫기');

    // ⋯ 빠른 메뉴로 지식 창고 이동 → 대화로 복귀
    await click('#btn-quick'); await sleep(150);
    await click('#quick-menu [data-quick-view="knowledge"]');
    await page.waitForSelector('#kb-search', { timeout: 10000 }); await sleep(200);
    ok((await $text('#view-title')) === '지식 창고', '빠른 메뉴 → 지식 창고 이동');
    ok(await page.$eval('#quick-menu', (el) => el.classList.contains('hidden')), '이동 후 빠른 메뉴 닫힘');
    ok(await page.$eval('.badges', (el) => getComputedStyle(el).display === 'none'), '지식 창고 화면 뱃지 숨김(설정·관리자만)');
    await click('#conv-list .conv-item'); await sleep(700);
    ok((await page.$$eval('.msg', (els) => els.length)) === 2, '대화로 복귀 → 메시지 2개');

    // 이어지는 대화 (기억 저장 → 질문)
    await page.type('#chat-input', '내 이름은 패이드야'); await click('#chat-send');
    await page.waitForFunction(() => document.querySelectorAll('.msg.ai').length >= 2 && !document.querySelector('#typing'), { timeout: 20000 });
    ok((await page.$$eval('.msg.ai .bubble', (els) => els[els.length - 1].innerText)).includes('패이드'), '이름 기억 저장 답변');
    await page.type('#chat-input', '내 이름이 뭐야?'); await click('#chat-send');
    await page.waitForFunction(() => document.querySelectorAll('.msg.ai').length >= 3 && !document.querySelector('#typing'), { timeout: 20000 });
    ok((await page.$$eval('.msg.ai .bubble', (els) => els[els.length - 1].innerText)).includes('패이드님이라고 기억'), '장기 기억으로 이름 답변');
    // 사이드바 대화 목록
    await sleep(400);
    const convTitles = await page.$$eval('#conv-list .conv-item .ct', (els) => els.map((e) => e.innerText.trim()));
    ok(convTitles.length === 1 && convTitles[0] === '한글이 뭐야?', '사이드바 대화 목록에 첫 질문 제목', convTitles.join(','));
    // 새 대화 버튼 → 빈 화면
    await click('#btn-new'); await sleep(300);
    ok(await $exists('.empty-chat'), '+ 새 대화 → 빈 대화 화면');
    // 다시 목록에서 첫 대화 열기
    await click('#conv-list .conv-item'); await sleep(600);
    ok((await page.$$eval('.msg', (els) => els.length)) === 6, '대화 다시 열기 → 메시지 6개 복원');
    // 새로고침 후 로그인 유지
    await page.reload({ waitUntil: 'networkidle0' });
    await page.waitForSelector('#app:not(.hidden)', { timeout: 15000 });
    await sleep(500);
    ok((await $text('#account-chip .nm')) === '패이드', '새로고침 후 로그인 유지');

    // ============================================================ 4. 기억 창고
    console.log('\n[4] 기억 창고');
    await click('#nav [data-view="memory"]');
    await page.waitForSelector('#mem-add', { timeout: 10000 });
    ok((await $text('#view-title')) === '기억 창고', '기억 창고 제목');
    let memTexts = await page.$$eval('.row-card', (els) => els.map((e) => e.innerText));
    ok(memTexts.some((t) => t.includes('이름') && t.includes('패이드')), '자동으로 기억된 이름 표시');
    await page.type('#mem-k', '좋아하는 것'); await page.type('#mem-v', '딸기');
    await click('#mem-add'); await sleep(500);
    memTexts = await page.$$eval('.row-card', (els) => els.map((e) => e.innerText));
    ok(memTexts.some((t) => t.includes('좋아하는 것') && t.includes('딸기')), '기억 추가');
    // 수정
    await page.click('.row-card [data-medit]'); await page.waitForSelector('#edit-v', { timeout: 5000 });
    await page.click('#edit-v', { clickCount: 3 }); await page.type('#edit-v', '딸기랑 초코');
    await click('#edit-save'); await sleep(500);
    memTexts = await page.$$eval('.row-card', (els) => els.map((e) => e.innerText));
    ok(memTexts.some((t) => t.includes('딸기랑 초코')), '기억 수정');
    // 삭제 (마지막 카드의 삭제 = 방금 추가한 것)
    const delIds = await page.$$eval('.row-card [data-mdel]', (els) => els.map((e) => e.dataset.mdel));
    ok(delIds.length === 2, '기억 2개');
    await page.click(`.row-card [data-mdel="${delIds[delIds.length - 1]}"]`); await sleep(500);
    ok((await page.$$eval('.row-card', (els) => els.length)) === 1, '기억 삭제 후 1개');

    // ============================================================ 5. 지식 창고
    console.log('\n[5] 지식 창고');
    await click('#nav [data-view="knowledge"]');
    await page.waitForSelector('#kb-search', { timeout: 10000 });
    ok((await $text('#view-title')) === '지식 창고', '지식 창고 제목');
    let kbTitles = await page.$$eval('.kb-title', (els) => els.map((e) => e.innerText.trim()));
    ok(kbTitles.includes('한글'), '한글 지식이 공용 저장소에 있음', kbTitles.join(','));
    ok(await page.$eval('#sw-autowiki-kb', (el) => el.classList.contains('on')), '자동 위키 검색 토글 ON');
    await page.type('#kb-q', '고양이'); await click('#kb-search');
    await page.waitForFunction(() => Array.from(document.querySelectorAll('.kb-title')).some((e) => e.innerText.includes('고양이')), { timeout: 30000 });
    ok(true, '위키백과에서 "고양이" 새로 배워 공용 지식에 저장');
    const kbBody = await page.$$eval('.kb-item .kb-body', (els) => els[0].innerText);
    ok(kbBody.length > 30, '지식 본문 표시', kbBody.slice(0, 30));
    ok(await page.$eval('.kb-src', (el) => el.href.startsWith('https://ko.wikipedia.org/wiki/')), '출처 링크 ko.wikipedia.org');
    // 자동 위키 검색 끄기 → 설정 저장 확인
    await click('#sw-autowiki-kb'); await sleep(500);
    let st = await apiGet('/api/settings');
    ok(st.body.settings.auto_wiki === false, '지식 창고 토글 → auto_wiki OFF 저장');
    await click('#sw-autowiki-kb'); await sleep(500);
    st = await apiGet('/api/settings');
    ok(st.body.settings.auto_wiki === true, '지식 창고 토글 → auto_wiki ON 복원');

    // ============================================================ 6. 가르치기 (승인 대기)
    console.log('\n[6] 가르치기 → 승인 대기');
    await click('#nav [data-view="teach"]');
    await page.waitForSelector('#teach-save', { timeout: 10000 });
    const approvedBefore = await page.$$eval('#view .list', (lists) => lists[1] ? lists[1].querySelectorAll('.row-card').length : 0);
    ok(approvedBefore >= 30, '기본 공용 가르침이 승인 목록에 있음', String(approvedBefore));
    await page.type('#teach-q', '아무거나 웹의 색은?'); await page.type('#teach-a', '보라색이에요!');
    await click('#teach-save'); await sleep(700);
    const mineTxt = await page.$$eval('#view .list', (lists) => lists[0].innerText);
    ok(mineTxt.includes('아무거나 웹의 색은') && mineTxt.includes('승인 대기 중'), '내가 올린 가르침에 "승인 대기 중" 뱃지');
    ok((await toastText()).includes('승인 대기열'), '가르치기 저장 토스트');
    await sleep(300);

    // ============================================================ 7. 설정
    console.log('\n[7] 설정');
    await click('#nav [data-view="settings"]');
    await page.waitForSelector('#sl-temp', { timeout: 10000 });
    const setTitle = await $text('#view-title');
    ok(setTitle === '설정', '설정 제목');
    const setTxt = await $text('#view');
    ok(setTxt.includes('영크크 모드') && setTxt.includes('자동 위키 검색') && setTxt.includes('생각 과정 표시') && setTxt.includes('창의성'), '설정 항목 4종');
    ok(await page.$eval('.badges', (el) => getComputedStyle(el).display !== 'none' && el.getBoundingClientRect().width > 0), '설정 화면 뱃지 표시');
    ok(await page.$eval('.switch[data-set="young_kk"]', (el) => el.classList.contains('on')), '영크크 모드 기본 ON');
    ok(await page.$eval('.switch[data-set="show_thinking"]', (el) => el.classList.contains('on')), '생각 과정 표시 기본 ON');
    ok(await page.$eval('#seg-theme [data-theme-set="light"]', (el) => el.classList.contains('on')), '테마 라이트 기본 선택');
    ok((await $text('.model-title')).includes('아무거나 v2'), '두뇌 카드 제목');
    const modelLine = await $text('.model-line');
    ok(modelLine.includes('1,275자') && modelLine.includes('2.05M') && modelLine.includes('11,823'), '두뇌 통계(글자·파라미터·말뭉치)', modelLine);
    // 설정 화면 전체가 보이게 키워서 캡처 (영크크 모드 ON + 테마 + Google/Discord 버튼 포함)
    const needH = await page.evaluate(() => { const v = document.querySelector('#view'); return Math.ceil(v.scrollHeight + 140); });
    await page.setViewport({ width: 1280, height: Math.max(800, Math.min(1500, needH)), deviceScaleFactor: 1 });
    await sleep(400); await clearToasts(); await sleep(60);
    await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_settings.png') });
    const oauthInSet = await page.$$eval('.oauth-btn[data-oauth]', (els) => els.map((e) => e.innerText));
    ok(oauthInSet.length === 2 && oauthInSet[0].includes('Google') && oauthInSet[1].includes('Discord'), '설정 계정 영역 Google·Discord 로그인 버튼', oauthInSet.join(','));
    await page.setViewport({ width: 1280, height: 800, deviceScaleFactor: 1 });
    await sleep(200);
    // 영크크 모드 OFF
    await click('.switch[data-set="young_kk"]'); await sleep(400);
    st = await apiGet('/api/settings');
    ok(st.body.settings.young_kk === false, '영크크 모드 OFF 저장');
    // 다크 테마
    await click('#seg-theme [data-theme-set="dark"]'); await sleep(500);
    ok((await page.evaluate(() => document.documentElement.dataset.theme)) === 'dark', '다크 테마 전환');
    await click('#seg-theme [data-theme-set="light"]'); await sleep(300);
    ok((await page.evaluate(() => document.documentElement.dataset.theme)) === 'light', '라이트 테마 복귀');
    // 글자 크기 · 창의성
    await page.$eval('#sl-font', (el) => { el.value = '14'; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); });
    await page.$eval('#sl-temp', (el) => { el.value = '0.8'; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); });
    await sleep(500);
    st = await apiGet('/api/settings');
    ok(st.body.settings.font_size === 14 && Math.abs(st.body.settings.temperature - 0.8) < 1e-6, '글자 크기 14pt · 창의성 0.8 저장', JSON.stringify(st.body.settings));
    ok((await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--fs-chat').trim())) === '16.8px', '글자 크기 CSS 반영');
    // 영크크 모드 OFF 상태에서 ㅋㅋㅋ → 차분한 답
    await gotoChat();
    await page.type('#chat-input', 'ㅋㅋㅋ'); await click('#chat-send');
    await page.waitForFunction(() => !document.querySelector('#typing') && document.querySelectorAll('.msg.ai').length >= 1 && document.querySelector('.msg.ai:last-of-type .bubble, .msg.ai .bubble') && true, { timeout: 20000 });
    await sleep(500);
    let lastAi = await page.$$eval('.msg.ai .bubble', (els) => els[els.length - 1].innerText);
    ok(lastAi.includes('재미있으셨군요'), '영크크 OFF → 차분한 표준어 답변', lastAi);
    // 다시 ON
    await click('#nav [data-view="settings"]'); await page.waitForSelector('.switch[data-set="young_kk"]', { timeout: 10000 });
    await click('.switch[data-set="young_kk"]'); await sleep(400);
    st = await apiGet('/api/settings');
    ok(st.body.settings.young_kk === true, '영크크 모드 다시 ON');
    await page.$eval('#sl-temp', (el) => { el.value = '0.4'; el.dispatchEvent(new Event('change', { bubbles: true })); });
    await page.$eval('#sl-font', (el) => { el.value = '12'; el.dispatchEvent(new Event('change', { bubbles: true })); });
    await sleep(400);

    // ============================================================ 8. 관리자 승인 패널
    console.log('\n[8] 관리자 승인 패널');
    await click('#nav [data-view="admin"]');
    await page.waitForSelector('#adm-token', { timeout: 10000 });
    ok((await $text('#view-title')).includes('관리자'), '관리자 화면');
    ok(await $exists('.lock-card'), '관리자 잠금 카드 표시');
    ok((await $text('.lock-card')).includes('ADMIN_TOKEN'), '잠금 카드 안내 문구');
    // 틀린 토큰 → 403 토스트
    await page.type('#adm-token', 'wrong-token'); await click('#adm-unlock'); await sleep(500);
    ok((await toastText()).includes('맞지 않아요'), '틀린 관리자 토큰 거부');
    await page.click('#adm-token', { clickCount: 3 }); await page.type('#adm-token', ADMIN_TOKEN);
    await click('#adm-unlock');
    await page.waitForSelector('.tabs', { timeout: 10000 }); await sleep(500);
    const queueTxt = await $text('#view');
    ok(queueTxt.includes('아무거나 웹의 색은') && queueTxt.includes('보라색이에요!'), '승인 대기열에 사용자가 올린 Q/A 표시');
    ok(queueTxt.includes('승인 대기 중') && queueTxt.includes('선생') === false, '대기 뱃지 표시');
    ok(queueTxt.includes('패이드'), '올린 사람 이름 표시');
    ok(await $exists('[data-approve]') && await $exists('[data-reject]') && await $exists('[data-remove]'), '승인·반려·삭제 버튼');
    await clearToasts(); await sleep(60);
    await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_admin.png') });

    // 승인 → 목록에서 사라지고 승인됨 카운트 증가
    await click('[data-approve]'); await sleep(800);
    ok((await toastText()).includes('승인'), '승인 토스트');
    const afterPending = await $text('#view');
    ok(!afterPending.includes('아무거나 웹의 색은'), '승인 후 대기 목록에서 제거');
    await click('[data-tab="approved"]'); await sleep(600);
    ok((await $text('#view')).includes('아무거나 웹의 색은'), '승인됨 탭에 표시');

    // ============================================================ 9. 다른 사용자에게 공유됐는지 (새 계정)
    console.log('\n[9] 다른 계정에 승인된 가르침 공유');
    await page.evaluate(() => fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' }));
    await page.reload({ waitUntil: 'networkidle0' });
    await page.waitForSelector('#login:not(.hidden)', { timeout: 15000 });
    await click('#btn-mode');
    await page.type('#in-name', '친구'); await page.type('#in-pw', 'friend-pw-1234'); await page.type('#in-pw2', 'friend-pw-1234');
    await click('#btn-auth');
    await page.waitForSelector('#app:not(.hidden)', { timeout: 15000 }); await sleep(500);
    ok((await $text('#account-chip .nm')) === '친구', '두 번째 계정 "친구" 로그인');
    ok((await page.$$eval('#conv-list .conv-item', (els) => els.length)) === 0, '다른 계정 대화 목록은 비어 있음(개인 데이터 격리)');
    await gotoChat();
    await page.type('#chat-input', '아무거나 웹의 색은?'); await click('#chat-send');
    await page.waitForFunction(() => document.querySelectorAll('.msg.ai .bubble').length >= 1 && !document.querySelector('#typing'), { timeout: 20000 });
    await sleep(300);
    lastAi = await $text('.msg.ai .bubble');
    ok(lastAi === '보라색이에요!', '승인된 가르침이 다른 계정에 공유됨', lastAi);
    ok((await $text('.msg.ai .ai-src')).includes('가르친 답'), '출처 라벨 "가르친 답"');
    // 비관리자는 관리자 API 403
    const forb = await apiGet('/api/admin/queue');
    ok(forb.status === 403, '비관리자 /api/admin/queue → 403', String(forb.status));
    // 관리자 메뉴는 있지만 잠금 카드
    await click('#nav [data-view="admin"]'); await sleep(600);
    ok(await $exists('.lock-card') && !(await $exists('.tabs')), '비관리자 관리자 화면 → 잠금 카드만');
    // 두 번째 계정 기억 질문엔 첫 계정 기억 없음
    await gotoChat();
    await page.type('#chat-input', '내 이름이 뭐야?'); await click('#chat-send');
    await page.waitForFunction(() => document.querySelectorAll('.msg.ai .bubble').length >= 2 && !document.querySelector('#typing'), { timeout: 20000 });
    await sleep(300);
    lastAi = await page.$$eval('.msg.ai .bubble', (els) => els[els.length - 1].innerText);
    ok(lastAi.includes('아직 이름은'), '다른 계정의 기억은 보이지 않음', lastAi);

    // ============================================================ 10. 모바일 390×844
    console.log('\n[10] 모바일 390×844');
    await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
    await page.reload({ waitUntil: 'networkidle0' });
    await page.waitForSelector('#app:not(.hidden)', { timeout: 15000 }); await sleep(700);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    ok(overflow <= 0, '모바일 가로 넘침 없음', 'overflow=' + overflow);
    ok(await page.$eval('#btn-menu', (el) => getComputedStyle(el).display !== 'none'), '모바일 메뉴 버튼 표시');
    ok(await page.$eval('#sidebar', (el) => el.getBoundingClientRect().right <= 1), '모바일 사이드바 숨김(off-canvas)');
    ok(await page.$eval('.badges', (el) => getComputedStyle(el).display === 'none'), '모바일 채팅 화면 뱃지 숨김(미니멀)');
    const topPill = await page.$eval('#top-pill', (el) => { const r = el.getBoundingClientRect(); return { l: r.left, r: r.right, w: r.width, vw: window.innerWidth }; });
    ok(topPill.r <= topPill.vw && topPill.l > 0 && topPill.w > 60, '모바일 상단 플로팅 pill 화면 안', JSON.stringify(topPill));
    const bubbleW = await page.$eval('.msg.ai .bubble', (el) => el.getBoundingClientRect().width);
    ok(bubbleW <= 390 - 24, '모바일 AI 텍스트 폭 맞춤(화면 안)', String(bubbleW));
    // 대화 다시 열기 위해 사이드바 열기
    await click('#btn-menu'); await sleep(400);
    ok(await page.$eval('#sidebar', (el) => el.getBoundingClientRect().left >= -1), '☰ 클릭 → 사이드바 열림');
    await click('#conv-list .conv-item'); await sleep(800);
    ok(await page.$eval('#sidebar', (el) => el.getBoundingClientRect().right <= 1), '대화 선택 → 사이드바 닫힘');
    ok(await $exists('.think-box'), '모바일에서도 생각 과정 표시');
    await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_mobile_chat.png') });
    // 상단 새 대화 아이콘 → ChatGPT형 미니멀 화면 캡처 (390×844)
    await click('#btn-new-top'); await sleep(500);
    ok(await $exists('.empty-chat'), '상단 새 대화 아이콘 → 빈 대화');
    await page.type('#chat-input', '안녕'); await click('#chat-send');
    await page.waitForFunction(() => document.querySelectorAll('.msg.ai .bubble').length >= 1 && !document.querySelector('#typing'), { timeout: 20000 });
    await sleep(300);
    ok((await $text('.msg.ai .bubble')).length > 0, '모바일 새 대화 AI 답변 표시');
    await click('.think-toggle'); await sleep(200);
    ok(await page.$eval('.think-box', (el) => el.classList.contains('collapsed')), '모바일 생각 과정 접기 동작');
    const over31 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    ok(over31 <= 0, '모바일 v31 채팅 가로 넘침 없음', 'overflow=' + over31);
    await clearToasts(); await sleep(60);
    await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_v31_mobile_chat.png') });
    // 모바일 설정 화면
    await click('#btn-menu'); await sleep(300); await click('#nav [data-view="settings"]'); await sleep(700);
    const over2 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    ok(over2 <= 0, '모바일 설정 화면 가로 넘침 없음', 'overflow=' + over2);
    const mBadge = await page.$eval('.badges', (el) => { const r = el.getBoundingClientRect(); return { d: getComputedStyle(el).display, right: r.right, w: r.width, vw: window.innerWidth }; });
    ok(mBadge.d !== 'none' && mBadge.w > 0 && mBadge.right <= mBadge.vw + 1, '모바일 설정 화면 뱃지 표시·화면 안', JSON.stringify(mBadge));
    await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_mobile_settings.png') });
    // 모바일 로그인 화면
    await page.evaluate(() => fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' }));
    await page.reload({ waitUntil: 'networkidle0' });
    await page.waitForSelector('#login:not(.hidden)', { timeout: 15000 }); await sleep(400);
    ok(await page.$eval('.login-left', (el) => getComputedStyle(el).display === 'none'), '모바일 로그인: 왼쪽 패널 숨기고 카드만');
    const over3 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    ok(over3 <= 0, '모바일 로그인 가로 넘침 없음', 'overflow=' + over3);
    await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_mobile_login.png') });

    // ============================================================ 11. 모션 최소화(prefers-reduced-motion) 존중
    console.log('\n[11] prefers-reduced-motion 존중');
    await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }]);
    await sleep(100);
    const red = await page.evaluate(() => { const d = document.createElement('div'); d.className = 'msg enter'; document.body.appendChild(d); const a = getComputedStyle(d).animationDuration; d.remove(); const b = getComputedStyle(document.querySelector('#btn-auth')).transitionDuration; return { anim: a, trans: b }; });
    ok(parseFloat(red.anim) <= 0.0011 && parseFloat(red.trans) <= 0.0011, 'prefers-reduced-motion: reduce → 등장 애니메이션·전환 즉시(0.001s)', JSON.stringify(red));
    await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'no-preference' }]);

    // ============================================================ 12. 콘솔 오류
    console.log('\n[12] 콘솔 오류');
    ok(consoleErrors.length === 0, '페이지/콘솔 오류 0건 (의도한 비관리자 403 응답 제외)', consoleErrors.slice(0, 5).join(' | '));

  } catch (e) {
    fail++; failures.push('예외: ' + e.message);
    console.error('E2E 예외:', e);
    try { await page.screenshot({ path: path.join(DOWNLOADS, 'anything_web_e2e_error.png') }); } catch (e2) { /* ignore */ }
  } finally {
    await br.close();
    child.kill('SIGKILL');
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (e) { /* ignore */ }
  }
  console.log(`\nE2E 결과: ${pass}개 통과 · ${fail}개 실패`);
  if (failures.length) console.log('실패 목록:\n - ' + failures.join('\n - '));
  process.exit(fail ? 1 : 0);
})();
