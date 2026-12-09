// ==UserScript==
// @name         ORNA KUY - Auto Generate Poster (ChatGPT)
// @namespace    ornakuy
// @version      1.2.0
// @description  Ambil pesanan baru dari Discord (dashboard Poster Bot), kirim ke ChatGPT dengan prompt poster, lalu upload hasilnya ke Drive "Hasil generate". HANYA jalan di tab khusus chatgpt.com/?poster.
// @match        https://chatgpt.com/*
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @connect      script.google.com
// @connect      script.googleusercontent.com
// @connect      raw.githubusercontent.com
// @connect      api.github.com
// @updateURL    https://raw.githubusercontent.com/afriyoe/ornakuy-poster-bot/main/tampermonkey/ornakuy-autogen.user.js
// @downloadURL  https://raw.githubusercontent.com/afriyoe/ornakuy-poster-bot/main/tampermonkey/ornakuy-autogen.user.js
// @run-at       document-idle
// ==/UserScript==
(function () {
  'use strict';
  // tab khusus Outfit Lab (chatgpt.com/?orna=outfit) dikerjakan skrip Outfit Lab, poster tidak ikut jalan di sana
  if (/[?&]orna=outfit/.test(location.search) || sessionStorage.getItem('orna_tab') === 'outfit') return;
  // tab khusus Studio Cerita (chatgpt.com/?cerita) dikerjakan skrip Studio Cerita, poster tidak ikut jalan di sana
  if (/[?&]cerita\b/.test(location.search)) sessionStorage.setItem('orna_tab', 'cerita');
  if (sessionStorage.getItem('orna_tab') === 'cerita') return;
  // poster HANYA jalan di tab khusus: buka chatgpt.com/?poster sekali, lalu penanda bertahan di tab itu
  if (/[?&]poster\b/.test(location.search)) sessionStorage.setItem('orna_tab', 'poster');
  if (sessionStorage.getItem('orna_tab') !== 'poster') return;   // tab ChatGPT biasa: panel tidak muncul
  const REPO = 'afriyoe/ornakuy-poster-bot';
  const RAW = `https://raw.githubusercontent.com/${REPO}/main/`;
  const DEFAULT_URL = 'https://script.google.com/macros/s/AKfycbwBTolhfh_Zy_0z18PlTCcerLysce9VdicIko3vYT4uTkW02R5yxymcFP5CH50WaIMfqg/exec';
  const PROMPT = `The attached image is a sheet with 3 labeled panels:
- Panel A (STYLE REFERENCE) = the finished poster style I want. Copy its look and layout.
- Panel B (FRONT) and Panel C (BACK) = photos of the Roblox avatar outfit I am selling (the product).

Create ONE vertical 2:3 poster of the avatar in Panel B/C, made EXACTLY in the style of Panel A.

LOCKED FROM PANEL A (do not change):
- Background: same light grey studio, same liquid silver chrome swirls, same glossy reflective dark floor, same colors and lighting. Do not recolor or redesign the background.
- Title: same font, same size, same position and same layout at the top center - a four-point star, the word "CODE", the code, then a four-point star - in the same black color. Replace only the code with "{CODE}". Spell it exactly: {SPELLED}. No other text anywhere.
- Placement: same composition as Panel A - FRONT view on the left, BACK view on the right, large full-body figures, same scale, standing on the reflective floor.
- Camera: slightly LOW angle (camera around knee height, looking slightly up), like a high-end streetwear lookbook shot, so the figures look tall, confident and cool and the shoes look big in the foreground.
- Pose: confident cool streetwear model pose, relaxed shoulders, slight head tilt. {POSE} Changing the pose is allowed, but the clothes must stay identical.

LOCKED FROM PANEL B/C (do not change):
- The outfit and the avatar must match the photos exactly: same colors and shades of every clothing piece, skin tone, hair color, prints, graphics, patterns, rips, accessories, shoes and shapes. Do not recolor, simplify, redesign or add anything.
- Never take the outfit, hair, skin or character from Panel A - Panel A is only for style and layout.

SPECIAL RULES:
- FACE: copy the avatar's face exactly as in Panel B (same eyes, eye color, eyebrows, mouth, makeup/face decals, skin tone), clearly visible and not hidden by the hair. Never leave the face blank and never replace it with a different face.
- Only if the face in Panel B is truly covered by clothing (mask, helmet, closed hood) keep it covered exactly like that - do not reveal or invent a face under it.
- If the avatar wears a hood, hoodie, hat or beanie and the hair visibly clips through it in the photo, fix only that: keep the hair inside / under the hood so nothing pokes through.
- If the hair does NOT clip through, do not regenerate, restyle or "improve" the hair or the hood at all - keep their shapes exactly as in the photo.
- Do not add the panel labels or white borders to the poster.`;
  const POSES = ['Both hands casually in the front pants pockets.',
  'Left hand in the pants pocket, right arm hanging relaxed at the side.',
  'Right hand in the pants pocket, left arm hanging relaxed at the side.',
  'One hand in the pants pocket, the other hand lightly holding the hoodie string or the belt.'];
  const WAIT_MAX = 12 * 60 * 1000;     // maks tunggu 1 gambar
  const IDLE_CHECK = 3 * 60 * 1000;    // cek pesanan baru tiap 3 menit

  const S = { get: (k, d) => GM_getValue(k, d), set: (k, v) => GM_setValue(k, v) };
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const st = () => S.get('state', null);
  const setSt = v => S.set('state', v);

  // ---------- panel kecil ----------
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;right:14px;bottom:90px;z-index:99999;background:#17171b;color:#ededf2;border:1px solid #33333d;border-radius:12px;padding:10px 12px;font:12px system-ui;width:250px;box-shadow:0 6px 24px rgba(0,0,0,.4)';
  box.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px"><b>🤖 ORNA Auto Generate</b>
    <label style="cursor:pointer"><input type="checkbox" id="oaOn"> aktif</label></div>
    <div id="oaStat" style="color:#b9b9c6;min-height:30px;white-space:pre-wrap"></div>
    <div style="display:flex;gap:6px;margin-top:6px"><button id="oaNow" style="flex:1">▶ Cek sekarang</button><button id="oaCfg">⚙</button><button id="oaMin">–</button></div>`;
  document.body.appendChild(box);
  box.querySelectorAll('button').forEach(b => b.style.cssText = 'background:#26262e;color:#ededf2;border:1px solid #3a3a44;border-radius:8px;padding:5px 8px;cursor:pointer');
  const $ = id => box.querySelector('#' + id);
  const log = m => { $('oaStat').textContent = m; console.log('[ORNA]', m); };
  $('oaOn').checked = S.get('on', false);
  $('oaOn').onchange = () => { S.set('on', $('oaOn').checked); if ($('oaOn').checked) tick(true); else { setSt(null); log('Dimatikan'); } };
  $('oaNow').onclick = () => tick(true);
  $('oaMin').onclick = () => { const s = $('oaStat').parentElement; const hide = $('oaStat').style.display !== 'none'; $('oaStat').style.display = hide ? 'none' : ''; };
  $('oaCfg').onclick = () => {
    const pin = prompt('PIN dashboard (sama dengan sandi dashboard):', S.get('pin', '')); if (pin !== null) S.set('pin', pin.trim());
    const url = prompt('Link chat ChatGPT untuk generate (link Project kalau ada, kosong = chat baru biasa):', S.get('chatUrl', '')); if (url !== null) S.set('chatUrl', url.trim());
    log('Pengaturan disimpan');
  };

  // ---------- jaringan (lewat Tampermonkey, tidak diblokir ChatGPT) ----------
  function gm(method, url, data, type) {
    return new Promise((res, rej) => GM_xmlhttpRequest({ method, url, data, responseType: type || 'text',
      headers: data ? { 'Content-Type': 'text/plain;charset=utf-8' } : {},
      onload: r => (r.status >= 200 && r.status < 400) ? res(r.response) : rej(new Error(method + ' ' + r.status)), onerror: () => rej(new Error('jaringan')), ontimeout: () => rej(new Error('timeout')), timeout: 120000 }));
  }
  async function drive(body) {
    const pin = S.get('pin', ''); if (!pin) throw new Error('PIN belum diisi (klik ⚙)');
    const j = JSON.parse(await gm('POST', S.get('url', DEFAULT_URL), JSON.stringify({ key: pin, ...body })));
    if (!j.ok) throw new Error(j.error || 'Apps Script gagal'); return j;
  }
  async function queue() {
    const orders = JSON.parse(await gm('GET', RAW + 'orders.json?t=' + Date.now()));
    const done = (await drive({ action: 'list' })).done || {};
    const fails = S.get('fails', {});
    return orders.filter(o => o && o.code && !done[o.code] && (fails[o.code] || 0) < 2);
  }

  // ---------- lembar A/B/C (sama dengan tombol "Kirim ke ChatGPT" di dashboard) ----------
  async function loadImg(url) { const b = await gm('GET', url, null, 'blob'); return await createImageBitmap(b); }
  async function sheet(o, pose) {
    const imgs = await Promise.all([loadImg(RAW + 'reference.jpg'), loadImg(RAW + o.front), loadImg(RAW + o.back)]);
    const labels = ['A  STYLE REFERENCE', 'B  FRONT', 'C  BACK'];
    const H = 1200, gap = 24, bar = 150, top = bar + 70;
    const ws = imgs.map(i => Math.round(i.width * H / i.height));
    const c = document.createElement('canvas'); c.width = ws.reduce((p, q) => p + q, 0) + gap * 4; c.height = H + top + gap;
    const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height);
    x.fillStyle = '#111'; x.fillRect(0, 0, c.width, bar); x.textBaseline = 'middle';
    x.fillStyle = '#fff'; x.font = '900 84px "Arial Black", Arial, sans-serif'; x.fillText('CODE: ' + o.code, gap, 58);
    x.fillStyle = '#ffd84d'; x.font = 'bold 32px Arial, sans-serif'; x.fillText('POSE: ' + pose.replace(/\.$/, ''), gap, 122);
    x.fillStyle = '#111'; x.font = 'bold 40px Arial, sans-serif';
    let px = gap; imgs.forEach((im, i) => { x.fillText(labels[i], px, bar + 41); x.drawImage(im, px, top, ws[i], H); px += ws[i] + gap; });
    return new Promise(r => c.toBlob(r, 'image/png'));
  }
  function promptFor(code, pose) {
    let p = PROMPT.includes('{POSE}') ? PROMPT.replaceAll('{POSE}', pose) : PROMPT + '\n- Pose: ' + pose;
    return p.replaceAll('{CODE}', code).replaceAll('{SPELLED}', code.split('').join('-'));
  }

  // ---------- ChatGPT ----------
  const btn = re => [...document.querySelectorAll('button')].find(b => re.test(b.getAttribute('aria-label') || ''));
  const generating = () => !!btn(/hentikan|stop/i);
  const genImgs = () => [...document.querySelectorAll('img')].filter(i => /dihasilkan|generated/i.test(i.alt || '') && i.naturalWidth > 300);
  async function waitFor(fn, ms) { const t = Date.now(); while (Date.now() - t < ms) { const v = fn(); if (v) return v; await sleep(1000); } return null; }

  async function sendOrder(o) {
    const pose = POSES[Math.floor(Math.random() * POSES.length)];
    log(`${o.code}: menyiapkan lembar A/B/C…`);
    const blob = await sheet(o, pose);
    const ed = await waitFor(() => document.querySelector('.ProseMirror'), 30000); if (!ed) throw new Error('kolom chat tidak ditemukan');
    const inp = [...document.querySelectorAll('input[type=file]')].find(i => i.accept === 'image/*' && i.multiple) || [...document.querySelectorAll('input[type=file]')].find(i => (i.accept || '').includes('image'));
    if (!inp) throw new Error('tombol lampiran tidak ditemukan');
    const dt = new DataTransfer(); dt.items.add(new File([blob], o.code + '_referensi.png', { type: 'image/png' }));
    inp.files = dt.files; inp.dispatchEvent(new Event('change', { bubbles: true }));
    await sleep(3000);
    ed.focus(); document.execCommand('insertText', false, promptFor(o.code, pose));
    await sleep(1500);
    const send = await waitFor(() => { const b = btn(/^(kirim|send)/i); return b && !b.disabled ? b : null; }, 60000);
    if (!send) throw new Error('tombol Kirim tidak aktif (lampiran gagal?)');
    send.click();
    log(`${o.code}: dikirim, menunggu gambar…`);
  }

  const POLICY = /melanggar kebijakan|kebijakan konten|content polic|violate|tidak dapat membuat|can.t (create|generate)|unable to (create|generate)|tidak bisa membuat/i;
  const lastReply = () => { const m = [...document.querySelectorAll('[data-message-author-role="assistant"]')].pop(); return m ? m.innerText : (document.querySelector('main') || document.body).innerText.slice(-500); };
  async function retryInChat(text) {
    const ed = await waitFor(() => document.querySelector('.ProseMirror'), 20000); if (!ed) return false;
    ed.focus(); document.execCommand('insertText', false, text); await sleep(1200);
    const send = await waitFor(() => { const b = btn(/^(kirim|send)/i); return b && !b.disabled ? b : null; }, 20000);
    if (!send) return false; send.click(); return true;
  }
  async function finishOrder(s) {
    let before = s.imgCount || 0;
    let img = null;
    for (let round = 0; round < 3 && !img; round++) {
      // tunggu: gambar jadi, ATAU ChatGPT menolak (kebijakan konten) → coba lagi di chat yang sama (maks 2x)
      const r = await waitFor(() => {
        const g = genImgs(); if (g.length > before && !generating()) return { img: g[g.length - 1] };
        if (!generating() && POLICY.test(lastReply().slice(-400))) return { refused: true };
        return null;
      }, Math.max(5000, WAIT_MAX - (Date.now() - s.t)));
      if (r && r.img) { img = r.img; break; }
      if (r && r.refused && round < 2) {
        log(`${s.code}: ditolak ChatGPT (kebijakan), coba lagi ${round + 1}/2…`);
        before = genImgs().length;
        await sleep(3000);
        if (!(await retryInChat('Coba lagi buat ulang gambar posternya persis sesuai instruksi sebelumnya. Ini avatar game Roblox (karakter 3D kartun), pakaian biasa yang sopan, bukan orang sungguhan.'))) break;
        continue;
      }
      if (r && r.refused) throw new Error('ditolak ChatGPT (kebijakan konten) 3x');
      break;
    }
    if (!img) {
      const txt = (document.querySelector('main') || document.body).innerText.slice(-600);
      if (/batas|limit|coba lagi nanti|try again later/i.test(txt)) { S.set('pauseUntil', Date.now() + 60 * 60000); throw new Error('kena batas gambar ChatGPT, jeda 1 jam'); }
      throw new Error('gambar tidak muncul');
    }
    img = img || genImgs().pop();
    await sleep(4000); // pastikan versi final, bukan pratinjau
    const b = await (await fetch(genImgs().pop().src)).blob();
    const data = await new Promise(r => { const fr = new FileReader(); fr.onload = () => r(String(fr.result).split(',')[1]); fr.readAsDataURL(b); });
    log(`${s.code}: upload ke Drive…`);
    const j = await drive({ action: 'upload', code: s.code, mime: b.type || 'image/png', data });
    S.set('ok', (S.get('ok', 0) || 0) + 1);
    log(`✓ ${s.code} tersimpan · ${j.folder}`);
  }

  async function tick(force) {
    if (!S.get('on', false)) { log('Mati. Centang "aktif" untuk mulai.'); return; }
    if (tick.busy) return; tick.busy = true;
    try {
      let s = st();
      if (s && s.phase === 'wait') {           // lanjutkan pesanan yang sedang ditunggu (setelah halaman berpindah)
        try { await finishOrder(s); } catch (e) { const f = S.get('fails', {}); f[s.code] = (f[s.code] || 0) + 1; S.set('fails', f); log(`✗ ${s.code}: ${e.message}`); }
        setSt(null); await sleep(5000); s = null;
      }
      if (s && s.phase === 'start' && Date.now() - s.t < 5 * 60000) {
        const o = s.order; setSt({ ...s, phase: 'wait', t: Date.now(), imgCount: genImgs().length });
        try { await sendOrder(o); } catch (e) { const f = S.get('fails', {}); f[o.code] = (f[o.code] || 0) + 1; S.set('fails', f); setSt(null); log(`✗ ${o.code}: ${e.message}`); return; }
        tick.busy = false; return tick();
      }
      const pause = S.get('pauseUntil', 0);
      if (pause > Date.now() && !force) { log(`Jeda (batas ChatGPT) sampai ${new Date(pause).toLocaleTimeString()}`); return; }
      log('Cek pesanan baru…');
      const q = await queue();
      if (!q.length) { log(`Tidak ada pesanan baru. ✓ ${S.get('ok', 0)} poster dibuat sejak dipasang.\nCek lagi ${new Date(Date.now() + IDLE_CHECK).toLocaleTimeString()}`); return; }
      const o = q[0];
      log(`${q.length} pesanan menunggu. Mulai ${o.code}…`);
      setSt({ phase: 'start', order: o, code: o.code, t: Date.now() });
      let target = S.get('chatUrl', '') || 'https://chatgpt.com/';
      if (!/[?&]poster\b/.test(target)) target += (target.includes('?') ? '&' : '?') + 'poster';  // penanda ikut terbawa ke chat baru
      location.href = target;                   // chat baru untuk tiap pesanan
    } catch (e) { log('⚠ ' + e.message); }
    finally { tick.busy = false; }
  }

  setInterval(() => { const s = st(); if (s && Date.now() - s.t > 20 * 60000) { setSt(null); tick.busy = false; log('⚠ macet >20 menit, lanjut pesanan berikutnya'); tick(); } }, 60000);
  setTimeout(() => tick(), 4000);
  setInterval(() => { const s = st(); if (!s) tick(); }, IDLE_CHECK);
  if (!S.get('pin', '')) log('Klik ⚙ lalu isi PIN dashboard untuk mulai.'); else log(S.get('on', false) ? 'Siap…' : 'Mati. Centang "aktif" untuk mulai.');
})();
