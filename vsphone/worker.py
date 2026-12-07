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


def post_link(user, since, tries=4):
    """Link postingan terbaru akun TikTok, gratis dari halaman embed kreator. None kalau belum muncul."""
    if not user:
        return None
    import requests
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    for i in range(tries):
        time.sleep(45 if i == 0 else 60)  # TikTok butuh waktu memproses postingan
        try:
            html = requests.get(f"https://www.tiktok.com/embed/@{user}", headers={"User-Agent": ua}, timeout=30).text
            ids = [int(x) for x in re.findall(r'"id":"(7\d{18})","desc"', html)]
            if ids and (max(ids) >> 32) >= since - 300:  # id TikTok = waktu posting (detik) << 32
                return f"https://www.tiktok.com/@{user}/video/{max(ids)}"
            print(f"   link: postingan baru belum muncul (coba {i + 1}/{tries})")
        except Exception as e:
            print("   link: gagal cek:", e)
    return None


def notify(job, pad, status, reason="", files=(), label="", since=None):
    """Kirim hasil ke Discord (secret DISCORD_WEBHOOK_VSPHONE) + screenshot bukti."""
    url = os.environ.get("DISCORD_WEBHOOK_VSPHONE", "")
    if not url:
        return
    import json
    import requests
    color = {"sukses": 0x3ECF8E, "gagal": 0xFF5C5C, "hp_dipakai": 0xF5B04C}.get(status, 0x7AA7FF)
    icon = {"sukses": "✅", "gagal": "❌", "hp_dipakai": "⚠️"}.get(status, "ℹ️")
    kind = "🖼 Foto slide" if job.get("type") == "slide" else "🎬 Video"
    it = (job.get("items") or {}).get(pad) or {}
    v = it.get("video") or job.get("video") or {}
    title = f"{icon} {label or pad} · {kind}" + (f" · jadwal {job['slot']}" if job.get("slot") else " · manual")
    desc = {"sukses": "Berhasil diposting" if not job.get("dryRun") else "Dry run OK (berhenti sebelum Post, tidak diposting)",
            "gagal": "Gagal", "hp_dipakai": "HP sedang kamu pakai — posting ditunda otomatis, bot mencoba lagi setelah HP tidak disentuh 10 menit"}.get(status, status)
    fields = []
    if v.get("name"):
        fields.append({"name": "Video", "value": f"{v.get('name')} ({v.get('folder', '')})"[:1000], "inline": False})
    if reason and status != "sukses":
        fields.append({"name": "Alasan", "value": reason[:1000], "inline": False})
    m = re.search(r"@([\w.]+)", label or "")
    if status == "sukses":
        files = ()  # sukses: kirim link postingan, bukan screenshot
        if m:
            link = None if job.get("dryRun") else post_link(m.group(1), since or time.time())
            fields.insert(0, {"name": "Link postingan" if link else "Cek postingan (profil)",
                              "value": link or f"https://www.tiktok.com/@{m.group(1)}", "inline": False})
            if link:
                print("   link:", link)
    emb = {"title": title[:250], "description": desc, "color": color, "fields": fields,
           "footer": {"text": f"ORNA KUY Auto Post · job {job.get('id')}"}}
    files = [f for f in files if os.path.exists(f)][-3:]
    if files:
        emb["image"] = {"url": f"attachment://{os.path.basename(files[-1])}"}
    try:
        mp = {f"files[{i}]": (os.path.basename(f), open(f, "rb"), "image/jpeg") for i, f in enumerate(files)}
        requests.post(url, data={"payload_json": json.dumps({"username": "ORNA KUY Auto Post", "embeds": [emb]})}, files=mp or None, timeout=60)
    except Exception as e:
        print("   (gagal kirim ke Discord:", e, ")")


def dev_name(file_id, name, kind):
    """Nama file tetap di HP per file Drive → bisa disiapkan duluan (jam 03:00) dan dipakai lagi."""
    if kind == "photo":
        return f"orna_p_{file_id[:16]}.jpg"
    ext = os.path.splitext(name or "")[1].lower() or ".mp4"
    return f"orna_v_{file_id[:16]}{ext}"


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
    bot_touch = {}  # kapan bot terakhir memakai tiap HP (supaya sentuhan bot sendiri tidak dianggap "HP dipakai")
    try:
        st = drive({"action": "vs_state"})
        labels = {d["pad"]: (d.get("label") or d["pad"]) + (" " + d["name"] if d.get("name") else "") for d in st.get("devices", [])}
        providers = {d["pad"]: d.get("provider") or "vsphone" for d in st.get("devices", [])}
        for jj in st.get("jobs", []):
            for pp, ii in (jj.get("items") or {}).items():
                if ii.get("status") in ("sukses", "gagal", "uploading", "posting") and ii.get("t"):
                    bot_touch[pp] = max(bot_touch.get(pp, 0), ii["t"])
    except Exception:
        labels, providers = {}, {}
    clients = {}
    lo, hi = (job.get("delay") or [3, 15])[:2]
    done_one = False
    try:
        for pad in pads:
            it = (job.get("items") or {}).get(pad) or {}
            if it.get("status") == "sukses" or (it.get("status") == "gagal" and not only_pad):
                continue  # tombol Lanjutkan / ulang manual (only_pad) boleh mengulang yang gagal
            fresh = drive({"action": "vs_job_get", "id": job_id}).get("job") or {}
            if fresh.get("cancel"):
                update(job_id, pad, status="gagal", reason="dibatalkan")
                continue
            if done_one and hi:
                wait = random.uniform(float(lo), float(hi)) * 60
                print(f"Jeda {wait / 60:.1f} menit sebelum {pad}…")
                update(job_id, pad, status="pending", reason=f"menunggu jeda {wait / 60:.0f} menit")
                time.sleep(wait)
            if kind == "warm":  # scrolling otomatis saat HP kosong: 1 kali jalan, tanpa ulang & tanpa Discord
                p = None
                try:
                    pv = providers.get(pad, "vsphone")
                    vs = clients.get(pv) or clients.setdefault(pv, VSPhone(provider=pv))
                    p = TikTokPoster(vs, pad, f"out/{job_id}_{pad}_warm")
                    p.on_status = lambda s, pad=pad: update(job_id, pad, status=s)
                    p.check_idle()
                    st = p.warm(it.get("keyword") or "roblox outfit ideas", float(it.get("minutes") or 10),
                                float(it.get("likeRate") or 0.3), like=not job.get("dryRun"))
                    update(job_id, pad, status="sukses", watched=st["watched"], likes=st["likes"],
                           reason=f"{st['watched']} video ditonton · {st['likes']} like")
                except HpDipakai as e:
                    st = getattr(p, "warm_stats", None) or {"watched": 0, "likes": 0}
                    print(f"⏭ {pad}: {e}")
                    update(job_id, pad, status="dilewati", watched=st["watched"], likes=st["likes"],
                           reason="HP dipakai orang — scrolling dihentikan" + (f" ({st['watched']} video, {st['likes']} like)" if st["watched"] else ""))
                except Exception as e:
                    traceback.print_exc()
                    update(job_id, pad, status="gagal", reason=str(e)[:200],
                           shots=send_shots(job_id, pad, sorted(glob.glob(f"out/{job_id}_{pad}_warm/*.jpg"))))
                continue
            caption = vary_caption(it.get("caption") if it.get("caption") is not None else job.get("caption", ""), job.get("spin"))
            for attempt in range(MAX_RETRY + 1):
                out = f"out/{job_id}_{pad}_{attempt}"
                try:
                    update(job_id, pad, status="uploading", reason=f"percobaan {attempt + 1}" if attempt else "")
                    pv = providers.get(pad, "vsphone")
                    vs = clients.get(pv) or clients.setdefault(pv, VSPhone(provider=pv))
                    p = TikTokPoster(vs, pad, out)
                    p.on_status = lambda s, pad=pad: update(job_id, pad, status=s)
                    if kind != "prefetch":
                        p.check_idle()  # orang memakai HP dalam 10 menit terakhir? → tunda (bot mengalah)
                    if kind == "prefetch":
                        fl = it.get("files") or []
                        photos = [(dev_name(f["id"], None, "photo"), (lambda f=f: media.url(f["id"], "foto.jpg")[0])) for f in fl if f["kind"] == "photo"]
                        if photos:
                            p.ensure_many(photos)
                        for f in fl:
                            if f["kind"] == "video":
                                p.ensure_file(dev_name(f["id"], f.get("name"), "video"), lambda f=f: media.url(f["id"], f.get("name"))[0])
                        n = len(fl)
                        update(job_id, pad, status="sukses", reason=f"{n} file siap di HP")
                        print(f"✓ {pad}: {n} file disiapkan")
                        done_one = True
                        break
                    if kind == "slide":
                        ids = list(it.get("photos") or []) + ([it["template"]] if it.get("template") else [])
                        files = [(dev_name(i, None, "photo"), (lambda i=i: media.url(i, "foto.jpg")[0])) for i in ids]
                        res = p.post_slides(files, caption, dry_run=job.get("dryRun", True))
                    else:
                        v = it.get("video") or job["video"]
                        res = p.post(None, caption, dry_run=job.get("dryRun", True), file_name=dev_name(v["id"], v.get("name"), "video"),
                                     url_fn=lambda v=v: media.url(v["id"], v.get("name"))[0])
                    t_post = time.time()
                    update(job_id, pad, status="sukses", shots=send_shots(job_id, pad, p.shots),
                           reason="dry run: berhenti sebelum Post" if res == "dry_run_ok" else "")
                    print(f"✓ {pad}: {res}")
                    notify(job, pad, "sukses", label=labels.get(pad, ""), since=t_post)
                    done_one = True
                    break
                except HpDipakai as e:
                    print(f"⚠ {pad}: {e}")
                    now = int(time.time() * 1000)
                    first = it.get("busyFirst") or now
                    if now - first > 6 * 3600000:
                        update(job_id, pad, status="gagal", reason="HP dipakai terus selama 6 jam — posting dibatalkan")
                        notify(job, pad, "gagal", "HP dipakai terus selama 6 jam — posting dibatalkan", label=labels.get(pad, ""))
                        break
                    # busySince diperbarui tiap kali → Apps Script terus cek ulang tiap ±15 menit sampai HP bebas
                    update(job_id, pad, status="hp_dipakai", reason=str(e), busySince=now, busyFirst=first)
                    if not it.get("busyFirst"):  # kabari sekali saja
                        notify(job, pad, "hp_dipakai", str(e), label=labels.get(pad, ""))
                    break
                except Exception as e:
                    err = str(e)[:200]
                    traceback.print_exc()
                    print(f"✗ {pad} percobaan {attempt + 1}: {err}")
                    if attempt == MAX_RETRY:
                        update(job_id, pad, status="gagal", reason=err, shots=send_shots(job_id, pad, sorted(glob.glob(f"{out}/*.jpg"))))
                        notify(job, pad, "gagal", err, files=sorted(glob.glob(f"{out}/*.jpg")), label=labels.get(pad, ""))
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
