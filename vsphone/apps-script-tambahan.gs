/* ===== VSPhone Auto Post (tambahan untuk Kode.gs "Ornakuy Poster") =====
 * Antrean posting disimpan di Script Properties, bukti screenshot di Drive folder "VSPhone Bukti".
 * Worker GitHub Actions (vsphone-post.yml) mengambil job & mengirim status balik lewat aksi vs_*.
 */
const VS_WORKFLOW = 'vsphone-post.yml';

function vsProps_() { return PropertiesService.getScriptProperties(); }
function vsGet_(id) { const v = vsProps_().getProperty('vsj_' + id); return v ? JSON.parse(v) : null; }
function vsPut_(j) { vsProps_().setProperty('vsj_' + j.id, JSON.stringify(j)); return j; }

function vsDispatch_(jobId) {
  const r = UrlFetchApp.fetch('https://api.github.com/repos/' + REPO + '/actions/workflows/' + VS_WORKFLOW + '/dispatches', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + GITHUB_TOKEN, Accept: 'application/vnd.github+json' },
    payload: JSON.stringify({ ref: 'main', inputs: { job_id: String(jobId) } })
  });
  if (r.getResponseCode() !== 204) throw new Error('GitHub ' + r.getResponseCode() + ': ' + r.getContentText().slice(0, 200));
}

function vsJobs_() {
  const all = vsProps_().getProperties();
  return Object.keys(all).filter(function (k) { return k.indexOf('vsj_') === 0; })
    .map(function (k) { try { return JSON.parse(all[k]); } catch (e) { return null; } })
    .filter(Boolean).sort(function (a, b) { return b.created - a.created; });
}

function vsAction_(body) {
  const a = body.action;
  if (a === 'vs_devices_get') {
    return { ok: true, devices: JSON.parse(vsProps_().getProperty('vs_devices') || '[]') };
  }
  if (a === 'vs_devices_set') {
    vsProps_().setProperty('vs_devices', JSON.stringify(body.devices || []));
    return { ok: true };
  }
  if (a === 'vs_jobs') {
    const jobs = vsJobs_();
    jobs.slice(40).forEach(function (j) { vsProps_().deleteProperty('vsj_' + j.id); }); // simpan 40 terakhir
    return { ok: true, jobs: jobs.slice(0, 40), now: Date.now() };
  }
  if (a === 'vs_job_get') {
    return { ok: true, job: vsGet_(body.id) };
  }
  const lock = LockService.getScriptLock(); lock.waitLock(20000);
  try {
    if (a === 'vs_job_create') {
      const j = body.job || {};
      if (!j.video || !j.video.id) throw new Error('Pilih video dulu');
      if (!j.pads || !j.pads.length) throw new Error('Pilih minimal 1 HP');
      const id = Utilities.formatDate(new Date(), TZ, 'yyMMddHHmmss') + Math.floor(Math.random() * 90 + 10);
      const items = {};
      j.pads.forEach(function (p) { items[p] = { status: 'pending' }; });
      const job = { id: id, created: Date.now(), when: Number(j.when) || 0, video: j.video, caption: String(j.caption || ''),
        pads: j.pads, dryRun: !!j.dryRun, delay: j.delay || [3, 15], spin: !!j.spin, status: 'scheduled', items: items };
      if (!job.when || job.when <= Date.now() + 60000) { job.status = 'queued'; vsPut_(job); vsDispatch_(id); }
      else vsPut_(job);
      return { ok: true, job: job };
    }
    if (a === 'vs_job_cancel') {
      const j = vsGet_(body.id); if (!j) throw new Error('Job tidak ada');
      if (j.status === 'scheduled' || j.status === 'queued') j.status = 'cancelled';
      else j.cancel = true; // worker berhenti sebelum HP berikutnya
      vsPut_(j); return { ok: true, job: j };
    }
    if (a === 'vs_job_delete') { vsProps_().deleteProperty('vsj_' + body.id); return { ok: true }; }
    if (a === 'vs_job_update') {
      const j = vsGet_(body.id); if (!j) throw new Error('Job tidak ada');
      if (body.status) j.status = body.status;
      if (body.pad) j.items[body.pad] = Object.assign(j.items[body.pad] || {}, body.item || {}, { t: Date.now() });
      vsPut_(j); return { ok: true, job: j };
    }
    if (a === 'vs_due') { // dipanggil cron worker: job terjadwal yang sudah waktunya
      const due = vsJobs_().filter(function (j) { return j.status === 'scheduled' && j.when <= Date.now(); });
      due.forEach(function (j) { j.status = 'queued'; vsPut_(j); });
      return { ok: true, ids: due.map(function (j) { return j.id; }) };
    }
  } finally { lock.releaseLock(); }
  if (a === 'vs_shot') {
    const root = subFolder_(DriveApp.getRootFolder(), 'VSPhone Bukti');
    const f = subFolder_(root, String(body.id)).createFile(
      Utilities.newBlob(Utilities.base64Decode(body.data), 'image/jpeg', String(body.name || 'shot') + '.jpg'));
    return { ok: true, fileId: f.getId(), url: f.getUrl() };
  }
  if (a === 'vs_upload') { // upload video baru dari dashboard (≤ ~35 MB) ke Konten Roblox / tanggal hari ini
    const folder = subFolder_(DriveApp.getFolderById(VIDEO_FOLDER_ID), todayName_());
    const f = folder.createFile(Utilities.newBlob(Utilities.base64Decode(body.data), body.mime || 'video/mp4', body.name || 'video.mp4'));
    return { ok: true, file: { id: f.getId(), name: f.getName(), mime: f.getMimeType(), size: f.getSize(), folder: folder.getName() } };
  }
  return null;
}
