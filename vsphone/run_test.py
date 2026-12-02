"""Tes posting 1 HP (default DRY RUN). Screenshot + dump layar disimpan di folder out/."""
import os
import signal
import sys
import traceback

sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone  # noqa: E402
from tiktok import TikTokPoster  # noqa: E402

pad = os.environ["PAD"].strip()
url = os.environ.get("VIDEO_URL", "").strip()
caption = os.environ.get("CAPTION") or "Tes ORNA KUY #roblox"
dry = os.environ.get("DRY_RUN", "true").lower() != "false"

host = None
fast = os.environ.get("FAST", "true").lower() != "false"
if not url and fast:
    from client import VSPhone as _V
    from tiktok import DCIM
    _out = _V(provider=os.environ.get("PROVIDER") or "vsphone").shell(pad, f"ls -t {DCIM}orna_* 2>/dev/null | head -1").strip()
    if _out.startswith("/"):
        print("Tes cepat: video sudah ada di HP, tidak download dari Drive")
if not url and not (fast and _out.startswith("/")):  # pakai video terbaru dari Drive (folder Konten Roblox)
    from source import TempHost, download_drive, latest_video
    v = latest_video()
    print(f"Video terbaru di Drive: {v['name']} ({v.get('folder')}, {round(v.get('size', 0) / 1e6, 1)} MB)")
    download_drive(v["id"], "/tmp/video.mp4")
    host = TempHost()
    ext = os.path.splitext(v["name"])[1].lower() or ".mp4"
    url = host.put("/tmp/video.mp4", f"orna_{v['id'][:8]}{ext}")
    print("Video siap dikirim ke HP")

def _timeout(*_):
    raise TimeoutError("lebih dari 15 menit, dihentikan")
signal.signal(signal.SIGALRM, _timeout)
signal.alarm(15 * 60)
p = TikTokPoster(VSPhone(provider=os.environ.get("PROVIDER") or "vsphone"), pad, "out")
print(f"HP {pad} · layar {p.w}x{p.h} · {'DRY RUN' if dry else 'POSTING SUNGGUHAN'}")
try:
    ext = os.path.splitext(url.split("?")[0])[1].lower()
    ext = ext if ext in (".mp4", ".mov") else ".mp4"
    print("HASIL:", p.post(url, caption, dry_run=dry, file_name=f"orna_{int(__import__('time').time())}{ext}", reuse=fast))
except Exception as e:
    traceback.print_exc()
    print("GAGAL:", e)
    sys.exit(1)
finally:
    if host:
        host.cleanup()
