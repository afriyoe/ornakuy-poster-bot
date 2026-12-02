/* ===== VSPhone Auto Post (tambahan untuk Kode.gs "Ornakuy Poster") =====
 * Job & pengaturan di Script Properties, bukti screenshot di Drive "VSPhone Bukti", template slide di "VSPhone Template".
 * Worker GitHub Actions (vsphone-post.yml, cron 15 menit) memanggil vs_due → job jadwal otomatis dibuat di sini.
 */
const VS_WORKFLOW = 'vsphone-post.yml';
const VS_AUTO_DEF = { on: false, times: ['09:00', '12:00', '16:00'], dryRun: true, delay: [3, 15], spin: true, capV: '', capS: '' };

function vsProps_() { return PropertiesService.getScriptProperties(); }
function vsJ_(k, d) { const v = vsProps_().getProperty(k); try { return v ? JSON.parse(v) : d; } catch (e) { return d; } }
function vsSet_(k, o) { vsProps_().setProperty(k, JSON.stringify(o)); }
function vsGet_(id) { return vsJ_('vsj_' + id, null); }
function vsPut_(j) { vsSet_('vsj_' + j.id, j); return j; }
function vsDevices_() { return vsJ_('vs_devices', []); }
function vsAuto_() { return Object.assign({}, VS_AUTO_DEF, vsJ_('vs_auto', {})); }
function vsDay_(d) { return Utilities.formatDate(d, TZ, 'yyyyMMdd'); }
function vsHM_(d) { return Utilities.formatDate(d, TZ, 'HH:mm'); }

function vsDispatch_(jobId, pad) {
  const inputs = { job_id: String(jobId || '') };
  if (pad) inputs.pad = String(pad);
  const r = UrlFetchApp.fetch('https://api.github.com/repos/' + REPO + '/actions/workflows/' + VS_WORKFLOW + '/dispatches', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + GITHUB_TOKEN, Accept: 'application/vnd.github+json' },
    payload: JSON.stringify({ ref: 'main', inputs: inputs })
  });
  if (r.getResponseCode() !== 204) throw new Error('GitHub ' + r.getResponseCode() + ': ' + r.getContentText().slice(0, 200));
}

function vsJobs_() {
  const all = vsProps_().getProperties();
  return Object.keys(all).filter(function (k) { return k.indexOf('vsj_') === 0; })
    .map(function (k) { try { return JSON.parse(all[k]); } catch (e) { return null; } })
    .filter(Boolean).sort(function (a, b) { return b.created - a.created; });
}

/** Folder video "D Mmm YYYY" untuk tanggal (hari ini - offset hari). */
function vsFolderName_(offset) {
  const d = new Date(Date.now() - offset * 864e5);
  return Number(Utilities.formatDate(d, TZ, 'd')) + ' ' + BULAN[Number(Utilities.formatDate(d, TZ, 'M')) - 1] + ' ' + Utilities.formatDate(d, TZ, 'yyyy');
}

/** Cari folder video berdasarkan nama ("29 Nov 2026" atau "29 Nov") di folder Konten Roblox. */
function vsFindFolder_(fname) {
  const parent = DriveApp.getFolderById(VIDEO_FOLDER_ID);
  const names = [fname, fname.replace(/ \d{4}$/, '')];
  for (let n = 0; n < names.length; n++) {
    const it = parent.getFoldersByName(names[n]);
    if (it.hasNext()) {
      const fo = it.next(); const files = []; const fi = fo.getFiles();
      while (fi.hasNext()) { const f = fi.next(); const mt = f.getMimeType();
        if (mt.indexOf('video/') === 0) files.push({ id: f.getId(), name: f.getName(), mime: mt, size: f.getSize(), t: f.getDateCreated().getTime() }); }
      files.sort(function (a, b) { return a.t - b.t; });
      return { folder: fo.getName(), files: files };
    }
  }
  return null;
}

/** Daftar posting harian per HP: [{time:'09:00', type:'video'|'slide', on:true}] (default 3 video). */
function vsSlots_(d) {
  let sl = d.slots;
  if (!sl || !sl.length) {
    sl = vsAuto_().times.map(function (t) { return { time: t, type: 'video', on: true }; });
    if (d.slideTime) sl.push({ time: d.slideTime, type: 'slide', on: true });
  }
  return sl.filter(function (x) { return x && x.time; }).sort(function (a, b) { return a.time < b.time ? -1 : 1; });
}

/** Rencana hari ini per HP: folder bahan (mundur sesuai urutan/offset) → video ke-n untuk posting video ke-n. */
function vsPlan_(groups) {
  groups = groups || listVideos_();
  return vsDevices_().map(function (d, i) {
    const off = Number(d.offset) || (i + 1);
    const fname = vsFolderName_(off);
    let g = groups.filter(function (x) { return x.folder.toLowerCase() === fname.toLowerCase(); })[0];
    if (!g) g = vsFindFolder_(fname); // folder lama di luar 21 folder terbaru
    const vids = g ? g.files.filter(function (f) { return f.mime.indexOf('video/') === 0; }) : [];
    let n = 0;
    return { pad: d.pad, label: d.label, on: !!d.on, folder: fname, found: !!g,
      slots: vsSlots_(d).map(function (s) {
        const o = { time: s.time, type: s.type, on: s.on !== false };
        if (s.type !== 'slide') { const v = vids[n++]; o.video = v ? { id: v.id, name: v.name, mime: v.mime, size: v.size, folder: fname } : null; }
        return o;
      }) };
  });
}

/** 9 foto acak dari folder Foto Avatar, tidak dipakai HP ini dalam 3 hari terakhir. */
function vsPickPhotos_(pad, n) {
  const hist = vsJ_('vs_sh_' + pad, []).filter(function (h) { return Date.now() - h.t < 3 * 864e5; });
  const used = {}; hist.forEach(function (h) { used[h.id] = 1; });
  const pool = listDone_().files.filter(function (f) { return !used[f.id]; });
  for (let i = pool.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); const t = pool[i]; pool[i] = pool[j]; pool[j] = t; }
  const pick = pool.slice(0, n);
  vsSet_('vs_sh_' + pad, hist.concat(pick.map(function (f) { return { id: f.id, t: Date.now() }; })));
  return pick.map(function (f) { return f.id; });
}

function vsNewId_() { return Utilities.formatDate(new Date(), TZ, 'yyMMddHHmmss') + Math.floor(Math.random() * 90 + 10); }

/** Buat job jadwal otomatis yang sudah waktunya (dipanggil dari vs_due). Video di jam yang sama digabung 1 job (jeda antar HP). */
function vsAutoJobs_() {
  const auto = vsAuto_(); const now = new Date(); const day = vsDay_(now); const hm = vsHM_(now);
  const made = [];
  if (!auto.on) return made;
  const due = function (t) { return hm >= t && hm < (('0' + (Number(t.slice(0, 2)) + 3)).slice(-2) + t.slice(2)); }; // jendela 3 jam
  const devs = vsDevices_(); const plan = vsPlan_(); const byTime = {};
  plan.forEach(function (p) {
    if (!p.on) return;
    const d = devs.filter(function (x) { return x.pad === p.pad; })[0] || {};
    p.slots.forEach(function (s) {
      if (!s.on || !due(s.time)) return;
      if (s.type === 'slide') {
        const key = 'vss_' + day + '_' + p.pad + '_' + s.time;
        if (vsProps_().getProperty(key)) return;
        vsProps_().setProperty(key, '1');
        const preKey = 'vs_pre_' + day + '_' + p.pad + '_' + s.time;
        const photos = vsJ_(preKey, null) || vsPickPhotos_(p.pad, 9);
        vsProps_().deleteProperty(preKey);
        const it = { status: 'pending', photos: photos, template: d.template || '', caption: d.capS || auto.capS || '' };
        if (photos.length < 9) { it.status = 'gagal'; it.reason = 'Foto kurang (' + photos.length + '/9) setelah aturan 3 hari'; }
        const items = {}; items[p.pad] = it;
        const job = { id: vsNewId_(), created: Date.now(), when: Date.now(), type: 'slide', auto: true, slot: s.time, pads: [p.pad], items: items,
          dryRun: !!auto.dryRun, delay: [0, 0], spin: !!auto.spin, status: 'queued', caption: '' };
        vsPut_(job); made.push({ id: job.id });
      } else {
        const key = 'vsa_' + day + '_' + p.pad + '_' + s.time;
        if (vsProps_().getProperty(key)) return;
        vsProps_().setProperty(key, '1');
        (byTime[s.time] = byTime[s.time] || []).push({ pad: p.pad, item: s.video
          ? { status: 'pending', video: s.video, caption: d.capV || auto.capV || '' }
          : { status: 'gagal', reason: 'Bahan tidak ada di folder ' + p.folder } });
      }
    });
  });
  Object.keys(byTime).forEach(function (t) {
    const items = {}; const pads = byTime[t].map(function (x) { items[x.pad] = x.item; return x.pad; });
    const job = { id: vsNewId_(), created: Date.now(), when: Date.now(), type: 'video', auto: true, slot: t, pads: pads, items: items,
      dryRun: !!auto.dryRun, delay: auto.delay, spin: !!auto.spin, status: 'queued', caption: '' };
    vsPut_(job); made.push({ id: job.id });
  });
  return made;
}

/** Jam 03:00: siapkan bahan hari ini di tiap HP (video + foto slide yang sudah dipilih). */
function vsPrefetchJob_() {
  const auto = vsAuto_(); if (!auto.on) return;
  const now = new Date(); const day = vsDay_(now); const hm = vsHM_(now);
  const at = auto.prefetchTime || '03:00';
  if (hm < at || vsProps_().getProperty('vsp_' + day)) return;
  vsProps_().setProperty('vsp_' + day, '1');
  const devs = vsDevices_(); const items = {}; const pads = [];
  vsPlan_().forEach(function (p) {
    if (!p.on) return;
    const d = devs.filter(function (x) { return x.pad === p.pad; })[0] || {};
    const files = [];
    p.slots.forEach(function (s) {
      if (!s.on || s.time <= hm) return; // jadwal yang sudah lewat tidak perlu disiapkan
      if (s.type === 'slide') {
        const photos = vsPickPhotos_(p.pad, 9);
        vsSet_('vs_pre_' + day + '_' + p.pad + '_' + s.time, photos);
        photos.concat(d.template ? [d.template] : []).forEach(function (id) { files.push({ id: id, kind: 'photo' }); });
      } else if (s.video) files.push({ id: s.video.id, name: s.video.name, kind: 'video' });
    });
    if (!files.length) return;
    pads.push(p.pad); items[p.pad] = { status: 'pending', files: files };
  });
  if (!pads.length) return;
  vsPut_({ id: vsNewId_(), created: Date.now(), when: Date.now(), type: 'prefetch', auto: true, slot: at, pads: pads, items: items,
    dryRun: false, delay: [0, 0], status: 'queued', caption: '' });
}

/** Kumpulkan pekerjaan yang sudah waktunya → job berstatus 'queued'. Kembalikan id job queued. */
function vsCollect_() {
  vsPrefetchJob_();
  vsAutoJobs_();
  const ids = [];
  vsJobs_().forEach(function (j) {
    let ch = false;
    if (j.status === 'scheduled' && j.when <= Date.now()) { j.status = 'queued'; ch = true; }
    if (j.status === 'menunggu' && !j.cancel) { // HP tadi sedang dipakai → cek ulang tiap ~15 menit selama 1 jam
      (j.pads || []).forEach(function (p) {
        const it = j.items[p] || {};
        if (it.status === 'hp_dipakai' && it.busySince && Date.now() - it.busySince < 60 * 60000 && Date.now() - (it.t || 0) > 14 * 60000) {
          it.status = 'pending'; it.reason = 'cek ulang otomatis'; j.status = 'queued'; ch = true;
        }
      });
    }
    if (ch) vsPut_(j);
    if (j.status === 'queued') ids.push(j.id);
  });
  return ids;
}

function vsAction_(body) {
  const a = body.action;
  if (a === 'vs_state') { // semua data untuk tab Auto Post dalam 1 panggilan
    const jobs = vsJobs_();
    jobs.slice(60).forEach(function (j) { vsProps_().deleteProperty('vsj_' + j.id); });
    return { ok: true, devices: vsDevices_(), auto: vsAuto_(), jobs: jobs.slice(0, 60), plan: vsPlan_(), now: Date.now() };
  }
  if (a === 'vs_job_get') return { ok: true, job: vsGet_(body.id) };
  const lock = LockService.getScriptLock(); lock.waitLock(25000);
  try {
    if (a === 'vs_devices_set') { vsSet_('vs_devices', body.devices || []); return { ok: true }; }
    if (a === 'vs_auto_set') { vsSet_('vs_auto', Object.assign(vsAuto_(), body.auto || {})); return { ok: true, auto: vsAuto_() }; }
    if (a === 'vs_job_create') { // posting manual dari dashboard
      const j = body.job || {};
      if (!j.video || !j.video.id) throw new Error('Pilih video dulu');
      if (!j.pads || !j.pads.length) throw new Error('Pilih minimal 1 HP');
      const devs = vsDevices_(); const items = {};
      j.pads.forEach(function (p) {
        const d = devs.filter(function (x) { return x.pad === p; })[0] || {};
        items[p] = { status: 'pending', caption: j.perHp ? (d.capV || j.caption || '') : (j.caption || '') };
      });
      const job = { id: vsNewId_(), created: Date.now(), when: Number(j.when) || 0, type: 'video', video: j.video, caption: String(j.caption || ''),
        pads: j.pads, dryRun: !!j.dryRun, delay: j.delay || [3, 15], spin: !!j.spin, status: 'scheduled', items: items };
      if (!job.when || job.when <= Date.now() + 60000) { job.status = 'queued'; vsPut_(job); vsDispatch_(job.id); } else vsPut_(job);
      return { ok: true, job: job };
    }
    if (a === 'vs_resume') { // tombol "Lanjutkan upload" setelah HP ditutup
      const j = vsGet_(body.id); if (!j) throw new Error('Job tidak ada');
      const pads = body.pad ? [body.pad] : j.pads.filter(function (p) { return (j.items[p] || {}).status === 'hp_dipakai'; });
      pads.forEach(function (p) { j.items[p] = Object.assign(j.items[p] || {}, { status: 'pending', reason: 'dilanjutkan manual', busySince: null }); });
      j.status = 'queued'; vsPut_(j); vsDispatch_(j.id, body.pad || '');
      return { ok: true, job: j };
    }
    if (a === 'vs_job_cancel') {
      const j = vsGet_(body.id); if (!j) throw new Error('Job tidak ada');
      if (j.status === 'scheduled' || j.status === 'queued' || j.status === 'menunggu') j.status = 'cancelled'; else j.cancel = true;
      vsPut_(j); return { ok: true, job: j };
    }
    if (a === 'vs_job_delete') { vsProps_().deleteProperty('vsj_' + body.id); return { ok: true }; }
    if (a === 'vs_job_update') {
      const j = vsGet_(body.id); if (!j) throw new Error('Job tidak ada');
      if (body.status) j.status = body.status;
      if (body.pad) j.items[body.pad] = Object.assign(j.items[body.pad] || {}, body.item || {}, { t: Date.now() });
      vsPut_(j); return { ok: true, job: j };
    }
    if (a === 'vs_due') { // worker: semua job queued (jadwal otomatis, manual terjadwal, cek ulang HP dipakai)
      return { ok: true, jobs: vsCollect_().map(function (id) { return { id: id }; }) };
    }
  } finally { lock.releaseLock(); }
  if (a === 'vs_shot') {
    const root = subFolder_(DriveApp.getRootFolder(), 'VSPhone Bukti');
    const f = subFolder_(root, String(body.id)).createFile(
      Utilities.newBlob(Utilities.base64Decode(body.data), 'image/jpeg', String(body.name || 'shot') + '.jpg'));
    return { ok: true, fileId: f.getId(), url: f.getUrl() };
  }
  if (a === 'vs_upload') { // video baru dari dashboard (≤ ~35 MB) → Konten Roblox / hari ini
    const folder = subFolder_(DriveApp.getFolderById(VIDEO_FOLDER_ID), todayName_());
    const f = folder.createFile(Utilities.newBlob(Utilities.base64Decode(body.data), body.mime || 'video/mp4', body.name || 'video.mp4'));
    return { ok: true, file: { id: f.getId(), name: f.getName(), mime: f.getMimeType(), size: f.getSize(), folder: folder.getName() } };
  }
  if (a === 'vs_template') { // foto template slide ke-10 per HP
    const folder = subFolder_(DriveApp.getRootFolder(), 'VSPhone Template');
    const f = folder.createFile(Utilities.newBlob(Utilities.base64Decode(body.data), body.mime || 'image/jpeg', 'template_' + body.pad + '_' + (body.name || 'foto.jpg')));
    return { ok: true, fileId: f.getId() };
  }
  return null;
}
