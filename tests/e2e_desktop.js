/* 아무거나 v3 데스크톱 로컬 서버 E2E (헤드리스 Chromium + puppeteer)
 * 실제 desktop.py 로컬 서버(127.0.0.1)를 띄워 웹 엔진 UI·애니메이션·로컬 가르치기·데스크톱 설정을 검사합니다.
 * 실행: APPDIR=/설치된/폴더 /workspace/work/node/bin/node tests/e2e_desktop.js
 *   APPDIR 미지정 시 이 저장소 루트. SHOTS 로 스크린샷 폴더 지정(기본 /workspace/downloads).
 */
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');
const puppeteer = require('/workspace/work/deps/node_modules/puppeteer');

const ROOT = path.resolve(__dirname, '..');
const APPDIR = process.env.APPDIR || ROOT;
const SHOTS = process.env.SHOTS || '/workspace/downloads';
const PORT = parseInt(process.env.DESK_PORT || '8242', 10);
const BASE = `http://127.0.0.1:${PORT}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let pass = 0, fail = 0; const failures = []; const consoleErrors = [];
function ok(cond, name, extra) {
  if (cond) { pass++; console.log('  ✓ ' + name); }
  else { fail++; failures.push(name + (extra ? ' — ' + extra : '')); console.log('  ✗ ' + name + (extra ? ' — ' + extra : '')); }
}

function startDesktop() {
  const child = spawn('python3', ['desktop.py', '--no-window', '--browser', 'none', '--no-sync', '--port', String(PORT),
    '--cloud-url', 'http://127.0.0.1:9', '--base-dir', APPDIR], { cwd: APPDIR, stdio: ['ignore', 'pipe', 'pipe'] });
  const info = { url: null, token: null, pid: null, stderr: '' };
  child.stdout.on('data', (d) => {
    for (const line of String(d).split(/\r?\n/)) {
      if (line.startsWith('ANYTHING_DESKTOP_URL=')) info.url = line.split('=')[1].trim();
      if (line.startsWith('ANYTHING_DESKTOP_TOKEN=')) info.token = line.split('=')[1].trim();
      if (line.startsWith('ANYTHING_DESKTOP_PID=')) info.pid = parseInt(line.split('=')[1], 10);
    }
  });
  child.stderr.on('data', (d) => { info.stderr += String(d); });
  return { child, info };
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const { child, info } = startDesktop();
  try {
    let healthy = false;
    for (let i = 0; i < 120; i++) {
      try { const r = await fetch(BASE + '/healthz'); if (r.ok) { healthy = true; break; } } catch (e) { /* not ready */ }
      await sleep(250);
    }
    if (!healthy) throw new Error('desktop server did not start: ' + info.stderr.slice(0, 600));
    console.log('  · desktop.py PID', info.pid, '→', info.url);

    const br = await puppeteer.launch({
      headless: 'new', protocolTimeout: 300000,
      args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--font-render-hinting=none'],
    });
    const page = await br.newPage();
    page.on('pageerror', (e) => consoleErrors.push('pageerror: ' + e.message));
    page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource.* (400|401|403|404|503)\b/.test(m.text())) consoleErrors.push('console: ' + m.text()); });

    const $text = (sel) => page.$eval(sel, (el) => el.innerText.trim()).catch(() => '');
    const $exists = async (sel) => !!(await page.$(sel));
    const click = async (sel) => { await page.waitForSelector(sel, { visible: true, timeout: 15000 }); await page.click(sel); };
    const toastText = () => page.evaluate(() => Array.from(document.querySelectorAll('#toasts .toast')).map((t) => t.textContent).join(' | '));
    const clearToasts = () => page.evaluate(() => { const t = document.querySelector('#toasts'); if (t) t.innerHTML = ''; });
    const waitReply = (n) => page.waitForFunction((k) => document.querySelectorAll('.msg.ai .bubble').length >= k && !document.querySelector('#typing'), { timeout: 30000 }, n);
    const sendChat = async (text, n) => {
      await page.type('#chat-input', text);
      await click('#chat-send');
      await waitReply(n);
      await sleep(350);
    };

    // ============================================================ 1. 데스크톱 로컬 서버 · 로그인 화면
    console.log('\n[1] 데스크톱 로컬 서버 · 로그인 화면');
    await page.setViewport({ width: 1280, height: 800, deviceScaleFactor: 1 });
    await page.goto(BASE + '/', { waitUntil: 'networkidle0', timeout: 60000 });
    await page.waitForSelector('#login:not(.hidden)', { timeout: 15000 });
    const cfg = await page.evaluate(async () => (await fetch('/api/config')).json());
    ok(cfg.desktop === true && cfg.features['가르치기'] === '즉시 반영(로컬)', '로컬 서버가 데스크톱 모드로 동작(/api/config.desktop)', JSON.stringify({ desktop: cfg.desktop, feat: cfg.features['가르치기'] }));
    ok(await page.$eval('#oauth-login', (el) => el.classList.contains('hidden')), '데스크톱 로그인: OAuth 영역 숨김(로컬 계정 전용)');
    ok((await $text('.login-note')).includes('이 PC 안에서만'), '데스크톱 로그인 안내 문구(이 PC 안에서만 저장)');
    ok((await $text('#login-sub')).includes('이 PC에 저장된'), '데스크톱 로그인 부제(이 PC에 저장된 내 계정)');
    ok((await page.title()) === '아무거나', '앱 창 제목 \"아무거나\"', await page.title());
    const hb = await page.evaluate(async () => (await fetch('/api/desktop/heartbeat', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desktop': '1' }, body: '{}' })).json());
    ok(hb.ok === true, '하트비트 엔드포인트 응답');
    const st0 = await page.evaluate(async () => (await fetch('/api/desktop/status')).json());
    ok(st0.ok && st0.version === '3.0.0-desktop' && st0.syncEnabled === false, '데스크톱 상태 API(버전 · 동기화 꺼짐)', JSON.stringify({ v: st0.version, sync: st0.syncEnabled }));
    ok(st0.dataDir && st0.dataDir.replace(/\\/g, '/').endsWith('/data'), '데이터 폴더는 설치 폴더의 data/', st0.dataDir);

    // ============================================================ 2. 로컬 계정 가입 → 앱 진입
    console.log('\n[2] 로컬 계정 가입 → 앱 진입');
    await click('#btn-mode');
    await page.type('#in-name', '패이드');
    await page.type('#in-pw', 'local-pw-1234');
    await page.type('#in-pw2', 'local-pw-1234');
    await click('#btn-auth');
    await page.waitForSelector('#app:not(.hidden)', { timeout: 15000 });
    await sleep(600);
    ok((await $text('#account-chip .nm')) === '패이드', '로컬 계정 \"패이드\" 로그인');
    ok((await $text('#account-chip .sub')).includes('로컬 데스크톱'), '계정 칩 \"로컬 데스크톱\" 표시');
    const navLabels = await page.$$eval('#nav .nav-item', (els) => els.map((e) => e.innerText.trim()));
    ok(navLabels.some((n) => n.includes('관리자')), '로컬 계정은 관리자(승인 패널 접근)', navLabels.join(','));
    await page.evaluate(() => fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ auto_wiki: false }) }));
    await page.evaluate(() => { window.__anim = { typing: null, typingAnim: '', typingDots: 0 }; const mo = new MutationObserver(() => { const dots = document.querySelectorAll('#typing .typing-dots i'); if (dots.length && !window.__anim.typing) { window.__anim.typing = true; window.__anim.typingDots = dots.length; window.__anim.typingAnim = getComputedStyle(dots[0]).animationName; } }); mo.observe(document.body, { childList: true, subtree: true }); });

    // ============================================================ 3. 채팅 · 애니메이션
    console.log('\n[3] 채팅 · 애니메이션');
    await page.type('#chat-input', '안녕');
    await click('#chat-send');
    let typingInfo = null;
    for (let i = 0; i < 60 && !typingInfo; i++) { typingInfo = await page.evaluate(() => (window.__anim && window.__anim.typing ? Object.assign({}, window.__anim) : null)); if (!typingInfo) await sleep(50); }
    ok(!!typingInfo && typingInfo.typingDots === 3 && typingInfo.typingAnim === 'dotBounce', '타이핑 점 3개 바운스(dotBounce)', JSON.stringify(typingInfo));
    await waitReply(1);
    const entrance = await page.$$eval('.msg.enter', (els) => els.map((e) => { const s = getComputedStyle(e); return { role: e.classList.contains('user') ? 'user' : 'ai', anim: s.animationName, dur: s.animationDuration }; }));
    ok(entrance.length >= 2 && entrance.every((e) => e.anim === 'msgIn' && e.dur === '0.22s'), '메시지 페이드+슬라이드 등장(msgIn · 220ms)', JSON.stringify(entrance));
    await sleep(300);
    ok(await page.$eval('.think-box', (el) => !el.classList.contains('collapsed') && el.offsetHeight > 40 && getComputedStyle(el).transitionProperty.includes('grid-template-rows')), '생각 과정 아코디언 펼쳐짐 + grid-template-rows 전환');
    const rows1 = await page.$$eval('.think-box .think-row', (els) => els.map((e) => e.querySelector('.k').innerText.trim()));
    ok(rows1.length === 4 && rows1.map((k) => k.split(' ')[0]).join('') === '①②③④', '생각 과정 4단계 ①②③④', rows1.join(' / '));
    await click('.think-toggle'); await sleep(420);
    ok(await page.$eval('.think-box', (el) => el.classList.contains('collapsed') && el.offsetHeight <= 2), '아코디언 접기 → 높이 0(부드럽게)');
    await click('.think-toggle'); await sleep(420);
    ok(await page.$eval('.think-box', (el) => !el.classList.contains('collapsed') && el.offsetHeight > 40), '아코디언 다시 펼치기');
    await click('#btn-quick'); await sleep(150);
    ok(await page.$eval('#quick-menu', (el) => getComputedStyle(el).animationName === 'menuIn'), '빠른 메뉴 등장 애니메이션(menuIn)');
    await page.keyboard.press('Escape'); await sleep(150);

    await sendChat('내 이름은 패이드야', 2);
    const ai2 = await page.$$eval('.msg.ai .bubble', (els) => els[els.length - 1].innerText);
    ok(ai2.includes('패이드'), '로컬 두뇌(초기 시작 자료) 대화 답변', ai2.slice(0, 40));
    const chrome = await page.evaluate(() => { const pick = (sel) => { const el = document.querySelector(sel); return el ? getComputedStyle(el).transitionProperty : null; }; return { pill: pick('#btn-quick'), act: pick('.msg.ai .act'), send: pick('#chat-send') }; });
    ok(['pill', 'act', 'send'].every((k) => chrome[k] && chrome[k].includes('transform')), '버튼 마이크로 모션(transform 전환)', JSON.stringify(chrome));

    // ============================================================ 4. 로컬 가르치기(즉시 반영)
    console.log('\n[4] 로컬 가르치기(즉시 반영)');
    await click('#nav [data-view="teach"]');
    await page.waitForSelector('#teach-q', { timeout: 10000 });
    ok((await $text('#teach-save')).includes('바로 배우기'), '데스크톱 가르치기 버튼 \"저장하고 바로 배우기\"');
    await page.type('#teach-q', '고양이의 장점은?');
    await page.type('#teach-a', '귀엽고 조용해요');
    await clearToasts();
    await click('#teach-save');
    await page.waitForFunction(() => Array.from(document.querySelectorAll('#toasts .toast')).some((t) => t.textContent.includes('바로 배웠어요')), { timeout: 15000 });
    ok((await toastText()).includes('바로 배웠어요'), '가르치기 → 승인 없이 바로 배웠어요 토스트', await toastText());
    await sleep(400);
    const mineBadge = await page.$$eval('.row-card .badge', (els) => els.map((e) => e.innerText.trim()));
    ok(mineBadge.includes('승인됨'), '내가 올린 가르침이 즉시 승인됨', mineBadge.join(','));
    // 채팅에서 방금 가르친 답 사용
    await click('#conv-list .conv-item'); await sleep(800);
    await sendChat('고양이의 장점은?', 3);
    const ai3 = await page.$$eval('.msg.ai .bubble', (els) => els[els.length - 1].innerText);
    ok(ai3.trim() === '귀엽고 조용해요', '가르친 답으로 바로 대답(로컬 /가르치기)', ai3.slice(0, 40));
    // 생각 과정을 펼친 최신 답변 상태로 데스크톱 스크린샷
    const lastThink = await page.evaluate(() => {
      const boxes = document.querySelectorAll('.think-box');
      if (!boxes.length) return 'none';
      const b = boxes[boxes.length - 1];
      if (b.classList.contains('collapsed')) { const btn = document.querySelectorAll('.think-toggle'); btn[btn.length - 1].click(); return 'opened'; }
      return 'already-open';
    });
    await sleep(450);
    await clearToasts(); await sleep(80);
    await page.screenshot({ path: path.join(SHOTS, 'amugeona_v3_desktop_animated.png') });
    ok(lastThink !== 'none', '데스크톱 스크린샷(펼친 생각 과정 포함) 저장', lastThink);

    // ============================================================ 5. 설정 — 데스크톱 카드 · 오프라인 안전
    console.log('\n[5] 설정 · 데스크톱 카드 · 오프라인 안전');
    await click('#nav [data-view="settings"]');
    await page.waitForSelector('#desk-sync', { timeout: 15000 });
    await sleep(300);
    ok((await $text('#view')).includes('아무거나 v3.0 · 웹 엔진 UI'), '설정에 데스크톱 v3 카드 표시');
    ok((await $text('#view')).includes('오프라인'), '온라인 서버 없이도 오프라인 표시(조용히 로컬 DB)');
    ok((await page.$$('[data-oauth]')).length === 0, '데스크톱 설정: OAuth 버튼 숨김');
    await clearToasts();
    await click('#desk-sync');
    await page.waitForFunction(() => Array.from(document.querySelectorAll('#toasts .toast')).some((t) => t.textContent.includes('연결하지 못했어요') || t.textContent.includes('오프라인')), { timeout: 20000 });
    ok(true, '오프라인 동기화 버튼 → 조용한 안내(크래시 없음)');
    await page.setViewport({ width: 1280, height: 1250, deviceScaleFactor: 1 }); await sleep(300);
    await page.screenshot({ path: path.join(SHOTS, 'amugeona_v3_desktop_settings.png') });
    await page.setViewport({ width: 1280, height: 800, deviceScaleFactor: 1 }); await sleep(200);

    // ============================================================ 6. 모바일 390×844
    console.log('\n[6] 모바일 390×844');
    await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
    await page.goto(BASE + '/', { waitUntil: 'networkidle0' });      // 해시 없이 다시 들어가 마지막 대화(채팅)로 복귀
    await page.waitForSelector('#app:not(.hidden)', { timeout: 15000 });
    await sleep(1200);
    ok(await $exists('.msg.ai .bubble') && !(await $exists('.toast[style*="opacity: 0"]')), '모바일 재접속 → 마지막 대화 불러오기');
    const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    ok(over <= 0, '모바일 데스크톱 채팅 가로 넘침 없음', 'overflow=' + over);
    ok(await page.$eval('#sidebar', (el) => el.getBoundingClientRect().right <= 1), '모바일 사이드바 off-canvas 유지');
    await clearToasts(); await sleep(100);
    await page.screenshot({ path: path.join(SHOTS, 'amugeona_v3_mobile_animated.png') });

    // ============================================================ 7. 콘솔 오류
    console.log('\n[7] 콘솔 오류');
    ok(consoleErrors.length === 0, '페이지/콘솔 오류 0건', consoleErrors.slice(0, 5).join(' | '));

    await br.close();

    // ============================================================ 8. 정상 종료(좀비 프로세스 없음)
    console.log('\n[8] 데스크톱 서버 정상 종료');
    const exitP = new Promise((resolve) => child.once('exit', (code, sig) => resolve({ code, sig })));
    const sr = await fetch(BASE + '/api/desktop/shutdown', { method: 'POST', headers: { 'X-Desktop-Token': info.token } });
    ok(sr.ok, '종료 API 응답(토큰 인증)');
    const ex = await Promise.race([exitP, sleep(8000).then(() => null)]);
    ok(!!ex && ex.code === 0, 'desktop.py 가 스스로 정상 종료(exit 0)', JSON.stringify(ex));
    let down = false;
    try { await fetch(BASE + '/healthz'); } catch (e) { down = true; }
    ok(down, '종료 후 로컬 포트 닫힘');
    const bad = await fetch(BASE + '/api/desktop/shutdown', { method: 'POST' }).catch(() => null);
    ok(bad === null, '종료 후 서버 응답 없음');
  } catch (e) {
    fail++; failures.push('예외: ' + e.message);
    console.error('E2E 예외:', e);
    try { child.kill('SIGKILL'); } catch (e2) { /* ignore */ }
  } finally {
    try { if (child.exitCode === null) child.kill('SIGKILL'); } catch (e) { /* ignore */ }
  }
  console.log(`\n데스크톱 E2E 결과: ${pass}개 통과 · ${fail}개 실패`);
  if (failures.length) console.log('실패 목록:\n - ' + failures.join('\n - '));
  process.exit(fail ? 1 : 0);
})();
