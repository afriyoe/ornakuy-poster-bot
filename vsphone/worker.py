"""Worker multi-post: ambil job dari Apps Script, posting ke semua HP BERSAMAAN (tiap HP satu thread).

  python worker.py --job <id> [--pad <padCode>]   jalankan 1 job (dashboard / tombol Lanjutkan)
  python worker.py --due                          cron: kerjakan semua job yang jatuh tempo (bersamaan)
  python worker.py --loop <menit>                  penjadwal: cek jadwal tiap 60 detik, job baru langsung jalan
"""
import base64
import glob
import os
import random
import re
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone  # noqa: E402
from source import TempHost, download_drive, drive  # noqa: E402
from tiktok import TikTokPoster  # noqa: E402
import instagram  # noqa: E402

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
    for attempt in range(4):  # status penting (mis. sukses) harus benar-benar tersimpan, jangan sampai job diulang
        try:
            return drive(body).get("job")
        except Exception as e:
            if attempt == 3:
                print("   (gagal kirim status setelah 4x:", e, ")")
            else:
                time.sleep(5 * (attempt + 1))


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


def notify(job, pad, status, reason="", files=(), label="", since=None, link=None):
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
        if link:
            fields.insert(0, {"name": "Link postingan", "value": link, "inline": False})
        elif m:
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
        self.host, self.cache, self.lock = None, {}, threading.Lock()

    def url(self, file_id, name):
        with self.lock:
            return self._url(file_id, name)

    def _url(self, file_id, name):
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


PAD_LOCK, PAD_WARM, _REG = {}, {}, threading.Lock()  # 1 tugas per HP sekaligus · sesi scrolling yang sedang jalan per HP


def pad_lock(pad):
    with _REG:
        return PAD_LOCK.setdefault(pad, threading.Lock())


def run_job(job_id, only_pad=None, media=None):
    """Semua HP di job dikerjakan BERSAMAAN (tiap HP satu thread). Posting/prefetch/promosi menghentikan scrolling di HP itu."""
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
    print(f"Job {job_id} ({kind}{' · ' + job['slot'] if job.get('slot') else ''}) → {len(pads)} HP bersamaan · {'DRY RUN' if job.get('dryRun') else 'POSTING'}")
    try:
        st = drive({"action": "vs_state"})
        labels = {d["pad"]: (d.get("label") or d["pad"]) + (" " + d["name"] if d.get("name") else "") for d in st.get("devices", [])}
        providers = {d["pad"]: d.get("provider") or "vsphone" for d in st.get("devices", [])}
        devs = {d["pad"]: d for d in st.get("devices", [])}
    except Exception:
        labels, providers, devs = {}, {}, {}
    clients, clients_lock = {}, threading.Lock()

    def client(pad):
        pv = providers.get(pad, "vsphone")
        with clients_lock:
            return clients.get(pv) or clients.setdefault(pv, VSPhone(provider=pv))

    def run_pad(pad):
        it = (job.get("items") or {}).get(pad) or {}
        if it.get("status") == "sukses" or (it.get("status") == "gagal" and not only_pad):
            return  # tombol Lanjutkan / ulang manual (only_pad) boleh mengulang yang gagal
        if kind != "warm":  # posting & tugas lain didahulukan: hentikan scrolling di HP ini
            ev = PAD_WARM.get(pad)
            if ev and not ev.is_set():
                print(f"⏹ {pad}: scrolling dihentikan, {kind} didahulukan")
                ev.set()
        lock = pad_lock(pad)
        if kind == "warm" and lock.locked():
            update(job_id, pad, status="dilewati", reason="HP sedang dipakai bot untuk tugas lain")
            return
        if not lock.acquire(timeout=40 * 60):  # tugas sebelumnya di HP ini macet → jangan ikut tertahan selamanya
            update(job_id, pad, status="gagal", reason="HP masih dipakai tugas bot lain yang macet ≥40 menit (dicoba ulang otomatis)")
            return
        try:
            fresh = drive({"action": "vs_job_get", "id": job_id}).get("job") or {}
            fit = (fresh.get("items") or {}).get(pad) or {}
            if fit.get("status") == "sukses" or (fit.get("status") == "gagal" and not only_pad):
                return  # sudah diposting run lain (status baru tersimpan setelah lock didapat) → jangan dobel
            if fresh.get("cancel"):
                update(job_id, pad, status="gagal", reason="dibatalkan")
                return
            if providers.get(pad) == "instagram":
                return do_ig(pad, it)
            if kind == "promo":
                return do_promo(pad)
            if kind == "warm":
                return do_warm(pad, it)
            do_post(pad, it)
        finally:
            lock.release()

    def ig_token(pad):
        d = devs.get(pad) or {}
        tok = (d.get("igToken") or "").strip()
        if not tok:
            raise RuntimeError("Token Instagram belum diisi (dashboard → akun Instagram → Token)")
        if not d.get("igPage"):  # token dari login Facebook → tukar sekali ke token Halaman (tidak kedaluwarsa)
            pt = instagram.page_token(tok)
            if pt:
                cur = drive({"action": "vs_state"}).get("devices", [])
                for x in cur:
                    if x.get("pad") == pad:
                        x["igToken"], x["igId"], x["igPage"] = pt[0], x.get("igId") or pt[1], 1
                drive({"action": "vs_devices_set", "devices": cur})
                d.update(igToken=pt[0], igId=d.get("igId") or pt[1], igPage=1)
                print(f"   token Facebook {pad} ditukar ke token Halaman (permanen)")
                return pt[0]
        if not d.get("igId") and time.time() * 1000 - (d.get("igTokenAt") or 0) > 7 * 864e5:  # token login Terpadu tidak perlu diperpanjang  # perpanjang tiap ±7 hari (berlaku 60 hari)
            try:
                new = instagram.refresh(tok)
                cur = drive({"action": "vs_state"}).get("devices", [])
                for x in cur:
                    if x.get("pad") == pad:
                        x["igToken"], x["igTokenAt"] = new, int(time.time() * 1000)
                drive({"action": "vs_devices_set", "devices": cur})
                print(f"   token Instagram {pad} diperpanjang 60 hari")
                tok = new
            except Exception as e:
                print("   (token belum bisa diperpanjang:", e, ")")
        return tok

    def do_ig(pad, it):  # Instagram: posting langsung lewat API resmi, tanpa HP
        if kind in ("prefetch", "warm", "promo"):
            update(job_id, pad, status="sukses", reason="tidak perlu untuk Instagram")
            return
        if kind == "slide":
            update(job_id, pad, status="gagal", reason="Akun Instagram hanya untuk Reels (video)")
            return
        caption = vary_caption(it.get("caption") if it.get("caption") is not None else job.get("caption", ""), job.get("spin"))
        v = it.get("video") or job.get("video") or {}
        path = f"/tmp/ig_{job_id}_{v.get('id', 'x')[:12]}{os.path.splitext(v.get('name') or '')[1] or '.mp4'}"
        for attempt in range(MAX_RETRY + 1):
            try:
                update(job_id, pad, status="uploading", reason=f"percobaan {attempt + 1}" if attempt else "")
                tok = ig_token(pad)
                if not os.path.exists(path):
                    print(f"   ambil video dari Drive: {v.get('name')}")
                    download_drive(v["id"], path)
                update(job_id, pad, status="posting")
                res = instagram.post_reel(tok, path, caption, dry_run=job.get("dryRun", True), ig_id=(devs.get(pad) or {}).get("igId") or None)
                update(job_id, pad, status="sukses", link=None if res == "dry_run_ok" else res,
                       reason="dry run: video diproses Instagram tapi tidak dipublish" if res == "dry_run_ok" else res)
                print(f"✓ {pad}: {res}")
                notify(job, pad, "sukses", label=labels.get(pad, ""), link=None if res == "dry_run_ok" else res)
                return
            except Exception as e:
                err = str(e)[:200]
                traceback.print_exc()
                print(f"✗ {pad} percobaan {attempt + 1}: {err}")
                if attempt == MAX_RETRY or "Token" in err:
                    update(job_id, pad, status="gagal", reason=err)
                    notify(job, pad, "gagal", err, label=labels.get(pad, ""))
                    return
                time.sleep(30)
        if os.path.exists(path):
            os.remove(path)

    def do_promo(pad):  # tarik data Promosi TikTok (akun utama) → screenshot ke Drive "VSPhone Promosi"
        try:
            p = TikTokPoster(client(pad), pad, f"out/{job_id}_{pad}_promo")
            p.on_status = lambda s: update(job_id, pad, status=s)
            shots = p.promo_shots()
            folder = time.strftime("%Y-%m-%d_%H%M", time.gmtime(time.time() + 7 * 3600)) + "_" + str(job_id)  # WIB
            ids = []
            for k, path in enumerate(shots):
                with open(path, "rb") as f:
                    data = base64.b64encode(f.read()).decode()
                ids.append(drive({"action": "vs_promo_shot", "folder": folder, "name": f"{k + 1:02d}.jpg", "data": data})["fileId"])
            update(job_id, pad, status="sukses", shots=ids[:3], n=len(ids), folder=folder,
                   reason=f"{len(ids)} screenshot Promosi tersimpan → dibaca otomatis di dashboard ORNA KUY")
            print(f"✓ {pad}: {len(ids)} screenshot Promosi → Drive/VSPhone Promosi/{folder}")
        except Exception as e:
            traceback.print_exc()
            update(job_id, pad, status="gagal", reason=str(e)[:200],
                   shots=send_shots(job_id, pad, sorted(glob.glob(f"out/{job_id}_{pad}_promo/*.jpg"))))

    def do_warm(pad, it):  # scrolling otomatis saat HP kosong: 1 kali jalan, tanpa ulang & tanpa Discord
        ev = threading.Event()
        PAD_WARM[pad] = ev
        p = None
        try:
            p = TikTokPoster(client(pad), pad, f"out/{job_id}_{pad}_warm")
            p.on_status = lambda s: update(job_id, pad, status=s)
            p.stop_event = ev
            st = p.warm(it.get("keyword") or "roblox outfit ideas", float(it.get("minutes") or 10),
                        float(it.get("likeRate") or 0.3), like=not job.get("dryRun"))
            stopped = ev.is_set()
            update(job_id, pad, status="sukses", watched=st["watched"], likes=st["likes"],
                   reason=f"{st['watched']} video ditonton · {st['likes']} like" + (" · dihentikan karena ada posting" if stopped else ""))
        except Exception as e:
            traceback.print_exc()
            st = getattr(p, "warm_stats", None) or {"watched": 0, "likes": 0}
            update(job_id, pad, status="gagal", reason=str(e)[:200], watched=st["watched"], likes=st["likes"],
                   shots=send_shots(job_id, pad, sorted(glob.glob(f"out/{job_id}_{pad}_warm/*.jpg"))))
        finally:
            if PAD_WARM.get(pad) is ev:
                PAD_WARM.pop(pad, None)

    def do_post(pad, it):
        caption = vary_caption(it.get("caption") if it.get("caption") is not None else job.get("caption", ""), job.get("spin"))
        for attempt in range(MAX_RETRY + 1):
            out = f"out/{job_id}_{pad}_{attempt}"
            try:
                update(job_id, pad, status="uploading", reason=f"percobaan {attempt + 1}" if attempt else "")
                p = TikTokPoster(client(pad), pad, out)
                p.on_status = lambda s: update(job_id, pad, status=s)
                if kind == "prefetch":
                    fl = it.get("files") or []
                    photos = [(dev_name(f["id"], None, "photo"), (lambda f=f: media.url(f["id"], "foto.jpg")[0])) for f in fl if f["kind"] == "photo"]
                    if photos:
                        p.ensure_many(photos)
                    for f in fl:
                        if f["kind"] == "video":
                            p.ensure_file(dev_name(f["id"], f.get("name"), "video"), lambda f=f: media.url(f["id"], f.get("name"))[0])
                    update(job_id, pad, status="sukses", reason=f"{len(fl)} file siap di HP")
                    print(f"✓ {pad}: {len(fl)} file disiapkan")
                    return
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
                return
            except Exception as e:
                err = str(e)[:200]
                traceback.print_exc()
                print(f"✗ {pad} percobaan {attempt + 1}: {err}")
                if attempt == MAX_RETRY:
                    update(job_id, pad, status="gagal", reason=err, shots=send_shots(job_id, pad, sorted(glob.glob(f"{out}/*.jpg"))))
                    notify(job, pad, "gagal", err, files=sorted(glob.glob(f"{out}/*.jpg")), label=labels.get(pad, ""))
                else:
                    time.sleep(20)

    def safe(pad):
        try:
            run_pad(pad)
        except Exception as e:
            traceback.print_exc()
            update(job_id, pad, status="gagal", reason=str(e)[:200])

    try:
        threads = [threading.Thread(target=safe, args=(pad,), name=f"{job_id}:{pad}", daemon=True) for pad in pads]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    finally:
        update(job_id, status="done")
        if own_media:
            media.cleanup()


def main():
    if "--job" in sys.argv:
        pad = sys.argv[sys.argv.index("--pad") + 1] if "--pad" in sys.argv else ""
        run_job(sys.argv[sys.argv.index("--job") + 1], pad or None)
    elif "--loop" in sys.argv:
        # penjadwal: cek jadwal tiap 60 detik selama N menit; tiap job jalan di thread sendiri (HP berbeda = bersamaan)
        minutes = float(sys.argv[sys.argv.index("--loop") + 1])
        end, active = time.time() + minutes * 60, {}
        while time.time() < end:
            try:
                for j in drive({"action": "vs_due"}).get("jobs", []):
                    key = j["id"] + ":" + (j.get("pad") or "")
                    if key in active and active[key].is_alive():
                        continue
                    print("▶ job", key)
                    t = threading.Thread(target=run_job, args=(j["id"], j.get("pad")), name=key, daemon=True)
                    active[key] = t
                    t.start()
            except Exception as e:
                print("(cek jadwal gagal:", e, ")")
            time.sleep(60)
        # tunggu yang masih jalan maks 15 menit, lalu keluar: tugas yang macet ikut berhenti (thread daemon) dan
        # Apps Script mengulangnya otomatis (job tanpa kabar ≥45 menit) → satu HP macet tidak menahan antrean selamanya
        stop_at = time.time() + 15 * 60
        for t in active.values():
            t.join(max(0, stop_at - time.time()))
    elif "--due" in sys.argv:
        jobs = drive({"action": "vs_due"}).get("jobs", [])
        print("Job jatuh tempo:", [j["id"] + (":" + j["pad"] if j.get("pad") else "") for j in jobs] or "-")
        threads = [threading.Thread(target=run_job, args=(j["id"], j.get("pad"))) for j in jobs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()


if __name__ == "__main__":
    main()
