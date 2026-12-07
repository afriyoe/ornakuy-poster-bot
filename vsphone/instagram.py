"""Posting Reels Instagram lewat API resmi Meta (Instagram API with Instagram Login) — tanpa HP.

Token akun disimpan di data perangkat (dashboard → akun Instagram → Token), diperpanjang otomatis tiap ±7 hari.
"""
import os
import time

import requests

API = "https://graph.instagram.com/v25.0"
UPLOAD = "https://rupload.facebook.com/ig-api-upload/v25.0"


class IGError(Exception):
    pass


def _j(r):
    try:
        j = r.json()
    except Exception:
        raise IGError(f"HTTP {r.status_code}: {r.text[:200]}")
    if "error" in j:
        e = j["error"]
        raise IGError(f"{e.get('message', e)} (kode {e.get('code')}/{e.get('error_subcode', '-')})")
    return j


def me(token):
    return _j(requests.get(f"{API}/me", params={"fields": "user_id,username", "access_token": token}, timeout=30))


def refresh(token):
    """Perpanjang token long-lived (berlaku 60 hari lagi). Kembalikan token baru."""
    j = _j(requests.get("https://graph.instagram.com/refresh_access_token",
                        params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=30))
    return j["access_token"]


def post_reel(token, path, caption, dry_run=False, log=print):
    """Upload video ke Meta (resumable), tunggu diproses, lalu publish. Kembalikan permalink (atau 'dry_run_ok')."""
    u = me(token)
    uid = u.get("user_id") or u.get("id")
    log(f"   Instagram: @{u.get('username')}")
    c = _j(requests.post(f"{API}/{uid}/media", data={"media_type": "REELS", "upload_type": "resumable",
                                                     "caption": caption, "share_to_feed": "true", "access_token": token}, timeout=60))
    cid = c["id"]
    size = os.path.getsize(path)
    log(f"   upload video {size / 1e6:.1f} MB…")
    with open(path, "rb") as f:
        r = requests.post(f"{UPLOAD}/{cid}", data=f, timeout=900,
                          headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    up = _j(r)
    if not up.get("success", True):
        raise IGError(f"upload gagal: {up}")
    log("   menunggu Instagram memproses video…")
    t0 = time.time()
    while True:
        s = _j(requests.get(f"{API}/{cid}", params={"fields": "status_code,status", "access_token": token}, timeout=30))
        code = s.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise IGError(f"video ditolak Instagram: {s.get('status') or code}")
        if time.time() - t0 > 15 * 60:
            raise IGError("Instagram memproses video lebih dari 15 menit")
        time.sleep(10)
    if dry_run:
        log("   DRY RUN: video siap, TIDAK dipublish")
        return "dry_run_ok"
    for k in range(3):
        try:
            m = _j(requests.post(f"{API}/{uid}/media_publish", data={"creation_id": cid, "access_token": token}, timeout=60))
            break
        except IGError:
            if k == 2:
                raise
            time.sleep(15)
    mid = m["id"]
    try:
        link = _j(requests.get(f"{API}/{mid}", params={"fields": "permalink", "access_token": token}, timeout=30)).get("permalink")
    except Exception:
        link = None
    log(f"   ✓ terposting: {link or mid}")
    return link or f"https://www.instagram.com/{u.get('username')}/"
