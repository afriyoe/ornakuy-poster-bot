"""Tahap 1: tes signing + daftar instance (+ opsional tes perintah ADB di 1 HP).

Catatan: repo ini publik, jadi log Actions juga publik. Script ini hanya
mencetak info minimal (padCode, status), tidak mencetak URL/screenshot.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone, VSPhoneError  # noqa: E402

vs = VSPhone(provider=os.environ.get('PROVIDER') or 'vsphone')
try:
    d = vs.infos(page=1, rows=50)
except VSPhoneError as e:
    print("GAGAL infos:", e)
    print("Kalau error signing/401: cek VSPHONE_AK/SK, atau coba isi variable VSPHONE_HOST.")
    sys.exit(1)

rows = d.get("pageData") or d.get("records") or d.get("list") or (d if isinstance(d, list) else [])
print("Signing OK. Kunci data yang dikembalikan:", list(d.keys()) if isinstance(d, dict) else type(d).__name__)
print(f"Jumlah instance: {len(rows)}")
for r in rows:
    keep = {k: r.get(k) for k in ("padCode", "padStatus", "vmStatus", "padType", "imageId", "deviceLevel") if k in r}
    print(" -", json.dumps(keep, ensure_ascii=False))
if rows:
    print("Nama field per instance:", sorted(rows[0].keys()))

pad = os.environ.get("TEST_PAD", "").strip()
if pad:
    print(f"\nTes perintah ADB di {pad}…")
    out = vs.shell(pad, "getprop ro.build.version.release; wm size; ls /sdcard/DCIM; pm list packages | grep -i -E 'musically|trill|tiktok'")
    print(out)
