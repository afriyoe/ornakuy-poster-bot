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
  const inputs = { job_id: String(jobId) };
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

/** Rencana hari ini: tiap HP → folder bahan (mundur sesuai urutan/offset) → video ke-slot. */
function vsPlan_(groups) {
  groups = groups || listVideos_();
  const auto = vsAuto_();
  return vsDevices_().filter(function (d) { return d.on; }).map(function (d, i) {
    const off = Number(d.offset) || (i + 1);
    const fname = vsFolderName_(off);
    const g = groups.filter(function (x) { return x.folder.toLowerCase() === fname.toLowerCase(); })[0];
    const vids = g ? g.files.filter(function (f) { return f.mime.indexOf('video/') === 0; }) : [];
    return { pad: d.pad, label: d.label, folder: fname, found: !!g,
      slots: auto.times.map(function (t, k) { const v = vids[k]; return { time: t, video: v ? { id: v.id, name: v.name, mime: v.mime, size: v.size, folder: fname } : null }; }) };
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

/** Buat job jadwal otomatis yang sudah waktunya (dipanggil dari vs_due). */
function vsAutoJobs_() {
  const auto = vsAuto_(); const now = new Date(); const day = vsDay_(now); const hm = vsHM_(now);
  const made = [];
  if (!auto.on) return made;
  const due = function (t) { return hm >= t && hm < (('0' + (Number(t.slice(0, 2)) + 3)).slice(-2) + t.slice(2)); }; // jendela 3 jam
  auto.times.forEach(function (t, k) {
    const key = 'vsa_' + day + '_' + k;
    if (!due(t) || vsProps_().getProperty(key)) return;
    vsProps_().setProperty(key, '1');
    const plan = vsPlan_(); const devs = vsDevices_(); const items = {}; const pads = [];
    plan.forEach(function (p) {
      const d = devs.filter(function (x) { return x.pad === p.pad; })[0] || {};
      const v = p.slots[k] && p.slots[k].video;
      pads.push(p.pad);
      items[p.pad] = v ? { status: 'pending', video: v, caption: d.capV || auto.capV || '' }
                       : { status: 'gagal', reason: 'Bahan tidak ada: folder ' + p.folder + ' video ke-' + (k + 1) };
    });
    if (!pads.length) return;
    const job = { id: vsNewId_(), created: Date.now(), when: Date.now(), type: 'video', auto: true, slot: t, pads: pads, items: items,
      dryRun: !!auto.dryRun, delay: auto.delay, spin: !!auto.spin, status: 'queued', caption: '' };
    vsPut_(job); made.push({ id: job.id });
  });
  vsDevices_().forEach(function (d) { // foto slide per HP
    if (!d.on || !d.slideTime) return;
    const key = 'vss_' + day + '_' + d.pad;
    if (!due(d.slideTime) || vsProps_().getProperty(key)) return;
    vsProps_().setProperty(key, '1');
    const photos = vsPickPhotos_(d.pad, 9);
    const it = { status: 'pending', photos: photos, template: d.template || '', caption: d.capS || auto.capS || '' };
    if (photos.length < 9) { it.status = 'gagal'; it.reason = 'Foto kurang (' + photos.length + '/9) setelah aturan 3 hari'; }
    const job = { id: vsNewId_(), created: Date.now(), when: Date.now(), type: 'slide', auto: true, slot: d.slideTime, pads: [d.pad],
      items: (function () { const o = {}; o[d.pad] = it; return o; })(), dryRun: !!auto.dryRun, delay: [0, 0], spin: !!auto.spin, status: 'queued', caption: '' };
    vsPut_(job); made.push({ id: job.id });
  });
  return made;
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
    if (a === 'vs_due') { // cron worker: job otomatis + jadwal manual + HP yang tadi sedang dipakai (cek ulang ≤ 60 menit)
      const out = vsAutoJobs_();
      vsJobs_().forEach(function (j) {
        if (j.status === 'scheduled' && j.when <= Date.now()) { j.status = 'queued'; vsPut_(j); out.push({ id: j.id }); }
        else if (j.status === 'menunggu' && !j.cancel) {
          (j.pads || []).forEach(function (p) {
            const it = j.items[p] || {};
            if (it.status === 'hp_dipakai' && it.busySince && Date.now() - it.busySince < 60 * 60000) out.push({ id: j.id, pad: p });
          });
        }
      });
      return { ok: true, jobs: out };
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
