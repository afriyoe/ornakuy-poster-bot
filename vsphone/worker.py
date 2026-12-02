"""Worker multi-post: ambil job dari Apps Script, posting ke tiap HP berurutan dengan jeda acak.

  python worker.py --job <id>   jalankan 1 job (dipicu dashboard)
  python worker.py --due        cek job terjadwal yang sudah waktunya (cron)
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
from tiktok import TikTokPoster  # noqa: E402

MAX_RETRY = 2


def vary_caption(caption, spin):
    """Spintax {a|b|c} selalu diproses; kalau spin=True urutan hashtag diacak."""
    text = re.sub(r"\{([^{}]*\|[^{}]*)\}", lambda m: random.choice(m.group(1).split("|")), caption)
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
    for p in files[-3:]:  # 3 screenshot terakhir cukup sebagai bukti
        try:
            with open(p, "rb") as f:
                data = base64.b64encode(f.read()).decode()
            name = f"{pad}_{os.path.basename(p)[:-4]}"
            ids.append(drive({"action": "vs_shot", "id": job_id, "name": name, "data": data})["fileId"])
        except Exception as e:
            print("   (gagal kirim screenshot:", e, ")")
    return ids


def run_job(job_id):
    job = drive({"action": "vs_job_get", "id": job_id}).get("job")
    if not job:
        print("Job tidak ditemukan:", job_id)
        return
    if job["status"] in ("cancelled", "done", "running"):
        print("Job dilewati, status:", job["status"])
        return
    update(job_id, status="running")
    v = job["video"]
    print(f"Job {job_id}: {v.get('name')} → {len(job['pads'])} HP · {'DRY RUN' if job.get('dryRun') else 'POSTING'}")
    host = TempHost()
    try:
        ext = os.path.splitext(v.get("name", ""))[1].lower() or ".mp4"
        download_drive(v["id"], "/tmp/video" + ext)
        url = host.put("/tmp/video" + ext, f"orna_{job_id}{ext}")
        vs = VSPhone()
        lo, hi = (job.get("delay") or [3, 15])[:2]
        for i, pad in enumerate(job["pads"]):
            fresh = drive({"action": "vs_job_get", "id": job_id}).get("job") or {}
            if fresh.get("cancel"):
                for p in job["pads"][i:]:
                    update(job_id, p, status="gagal", reason="dibatalkan")
                break
            if i > 0:
                wait = random.uniform(float(lo), float(hi)) * 60
                print(f"Jeda {wait / 60:.1f} menit sebelum {pad}…")
                update(job_id, pad, status="pending", reason=f"menunggu jeda {wait / 60:.0f} menit")
                time.sleep(wait)
            caption = vary_caption(job.get("caption", ""), job.get("spin"))
            last_err = ""
            for attempt in range(MAX_RETRY + 1):
                out = f"out/{pad}_{attempt}"
                try:
                    update(job_id, pad, status="uploading", reason=f"percobaan {attempt + 1}" if attempt else "")
                    p = TikTokPoster(vs, pad, out)
                    p.on_status = lambda s, pad=pad: update(job_id, pad, status=s)
                    res = p.post(url, caption, dry_run=job.get("dryRun", True), file_name=f"orna_{job_id}{ext}")
                    shots = send_shots(job_id, pad, p.shots)
                    update(job_id, pad, status="sukses", reason="dry run: berhenti sebelum Post" if res == "dry_run_ok" else "",
                           shots=shots)
                    print(f"✓ {pad}: {res}")
                    break
                except Exception as e:
                    last_err = str(e)[:200]
                    traceback.print_exc()
                    print(f"✗ {pad} percobaan {attempt + 1}: {last_err}")
                    if attempt == MAX_RETRY:
                        shots = send_shots(job_id, pad, sorted(glob.glob(f"{out}/*.jpg")))
                        update(job_id, pad, status="gagal", reason=last_err, shots=shots)
                    else:
                        time.sleep(20)
    finally:
        host.cleanup()
        update(job_id, status="done")


def main():
    if "--job" in sys.argv:
        run_job(sys.argv[sys.argv.index("--job") + 1])
    elif "--due" in sys.argv:
        ids = drive({"action": "vs_due"}).get("ids", [])
        print("Job jatuh tempo:", ids or "-")
        for jid in ids:
            run_job(jid)


if __name__ == "__main__":
    main()
