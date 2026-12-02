"""Worker multi-post: ambil job dari Apps Script, posting ke tiap HP berurutan dengan jeda acak.

  python worker.py --job <id> [--pad <padCode>]   jalankan 1 job (dashboard / tombol Lanjutkan)
  python worker.py --due                          cron: jadwal otomatis + jadwal manual + cek ulang HP yang dipakai
"""
import base64
import glob
import os
import random
import re
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone  # noqa: E402
from source import TempHost, download_drive, drive  # noqa: E402
from tiktok import HpDipakai, TikTokPoster  # noqa: E402

MAX_RETRY = 2
FINAL = ("sukses", "gagal")


def vary_caption(caption, spin):
    """Spintax {a|b|c} selalu diproses; kalau spin=True urutan hashtag diacak."""
    text = re.sub(r"\{([^{}]*\|[^{}]*)\}", lambda m: random.choice(m.group(1).split("|")), caption or "")
    if spin:
        tags = re.findall(r"#\w+", text)
        if len(tags) > 1:
            body = re.sub(r"\s*#\w+", "", text).rstrip()
            random.shuffle(tags)
            text = (body + "\n" + " ".join(tags)).strip()
    return text


def update(job_id, pad=None, **kw):
    body = {"action": "vs_job_update", "id": job_id}
    if pad:
        body["pad"], body["item"] = pad, kw
    else:
        body.update(kw)
    try:
        return drive(body).get("job")
    except Exception as e:
        print("   (gagal kirim status:", e, ")")


def send_shots(job_id, pad, files):
    ids = []
    for p in files[-3:]:  # 3 screenshot terakhir sebagai bukti
        try:
            with open(p, "rb") as f:
                data = base64.b64encode(f.read()).decode()
            ids.append(drive({"action": "vs_shot", "id": job_id, "name": f"{pad}_{os.path.basename(p)[:-4]}", "data": data})["fileId"])
        except Exception as e:
            print("   (gagal kirim screenshot:", e, ")")
    return ids


class Media:
    """Unduh file Drive sekali, taruh sementara di GitHub Release → URL publik untuk VSPhone."""

    def __init__(self):
        self.host, self.cache = None, {}

    def url(self, file_id, name):
        if file_id not in self.cache:
            self.host = self.host or TempHost()
            ext = os.path.splitext(name or "")[1].lower() or ".mp4"
            local = f"/tmp/m_{file_id}{ext}"
            if ext in (".jpg", ".jpeg", ".png", ".webp"):
                j = drive({"action": "image", "id": file_id})
                with open(local, "wb") as f:
                    f.write(base64.b64decode(j["data"]))
                if "png" in j.get("mime", ""):
                    ext = ".png"
            else:
                download_drive(file_id, local)
            self.cache[file_id] = (self.host.put(local, f"orna_{file_id[:10]}{ext}"), ext)
        return self.cache[file_id]

    def cleanup(self):
        if self.host:
            self.host.cleanup()


def run_job(job_id, only_pad=None, media=None):
    job = drive({"action": "vs_job_get", "id": job_id}).get("job")
    if not job:
        print("Job tidak ditemukan:", job_id)
        return
    if job["status"] in ("cancelled", "done", "running") and not only_pad:
        print("Job dilewati, status:", job["status"])
        return
    own_media = media is None
    media = media or Media()
    update(job_id, status="running")
    kind = job.get("type", "video")
    pads = [only_pad] if only_pad else job["pads"]
    print(f"Job {job_id} ({kind}{' · ' + job['slot'] if job.get('slot') else ''}) → {len(pads)} HP · {'DRY RUN' if job.get('dryRun') else 'POSTING'}")
    vs = VSPhone()
    lo, hi = (job.get("delay") or [3, 15])[:2]
    done_one = False
    try:
        for pad in pads:
            it = (job.get("items") or {}).get(pad) or {}
            if it.get("status") in FINAL:
                continue
            fresh = drive({"action": "vs_job_get", "id": job_id}).get("job") or {}
            if fresh.get("cancel"):
                update(job_id, pad, status="gagal", reason="dibatalkan")
                continue
            if done_one and hi:
                wait = random.uniform(float(lo), float(hi)) * 60
                print(f"Jeda {wait / 60:.1f} menit sebelum {pad}…")
                update(job_id, pad, status="pending", reason=f"menunggu jeda {wait / 60:.0f} menit")
                time.sleep(wait)
            caption = vary_caption(it.get("caption") if it.get("caption") is not None else job.get("caption", ""), job.get("spin"))
            for attempt in range(MAX_RETRY + 1):
                out = f"out/{job_id}_{pad}_{attempt}"
                try:
                    update(job_id, pad, status="uploading", reason=f"percobaan {attempt + 1}" if attempt else "")
                    p = TikTokPoster(vs, pad, out)
                    p.on_status = lambda s, pad=pad: update(job_id, pad, status=s)
                    if attempt == 0:
                        p.check_idle()  # HP sedang dibuka orang? → minta ditutup dulu
                    if kind == "slide":
                        ids = list(it.get("photos") or []) + ([it["template"]] if it.get("template") else [])
                        urls = [media.url(i, "foto.jpg") for i in ids]
                        res = p.post_slides(urls, caption, dry_run=job.get("dryRun", True), tag=job_id)
                    else:
                        v = it.get("video") or job["video"]
                        url, ext = media.url(v["id"], v.get("name"))
                        res = p.post(url, caption, dry_run=job.get("dryRun", True), file_name=f"orna_{job_id}{ext}")
                    update(job_id, pad, status="sukses", shots=send_shots(job_id, pad, p.shots),
                           reason="dry run: berhenti sebelum Post" if res == "dry_run_ok" else "")
                    print(f"✓ {pad}: {res}")
                    done_one = True
                    break
                except HpDipakai as e:
                    print(f"⚠ {pad}: {e}")
                    update(job_id, pad, status="hp_dipakai", reason=str(e),
                           busySince=it.get("busySince") or int(time.time() * 1000))
                    break
                except Exception as e:
                    err = str(e)[:200]
                    traceback.print_exc()
                    print(f"✗ {pad} percobaan {attempt + 1}: {err}")
                    if attempt == MAX_RETRY:
                        update(job_id, pad, status="gagal", reason=err, shots=send_shots(job_id, pad, sorted(glob.glob(f"{out}/*.jpg"))))
                        done_one = True
                    else:
                        time.sleep(20)
    finally:
        j = drive({"action": "vs_job_get", "id": job_id}).get("job") or {}
        waiting = any((j.get("items") or {}).get(p, {}).get("status") == "hp_dipakai" for p in j.get("pads", []))
        update(job_id, status="menunggu" if waiting else "done")
        if own_media:
            media.cleanup()


def main():
    if "--job" in sys.argv:
        pad = sys.argv[sys.argv.index("--pad") + 1] if "--pad" in sys.argv else ""
        run_job(sys.argv[sys.argv.index("--job") + 1], pad or None)
    elif "--due" in sys.argv:
        jobs = drive({"action": "vs_due"}).get("jobs", [])
        print("Job jatuh tempo:", [j["id"] + (":" + j["pad"] if j.get("pad") else "") for j in jobs] or "-")
        media = Media()
        try:
            for j in jobs:
                run_job(j["id"], j.get("pad"), media)
        finally:
            media.cleanup()


if __name__ == "__main__":
    main()
