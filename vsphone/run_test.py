"""Tes posting 1 HP (default DRY RUN). Screenshot + dump layar disimpan di folder out/."""
import os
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
if not url:  # pakai video terbaru dari Drive (folder Konten Roblox)
    from source import TempHost, download_drive, latest_video
    v = latest_video()
    print(f"Video terbaru di Drive: {v['name']} ({v.get('folder')}, {round(v.get('size', 0) / 1e6, 1)} MB)")
    download_drive(v["id"], "/tmp/video.mp4")
    host = TempHost()
    url = host.put("/tmp/video.mp4", f"orna_{v['id'][:8]}.mp4")
    print("Video siap dikirim ke HP")

p = TikTokPoster(VSPhone(), pad, "out")
print(f"HP {pad} · layar {p.w}x{p.h} · {'DRY RUN' if dry else 'POSTING SUNGGUHAN'}")
try:
    print("HASIL:", p.post(url, caption, dry_run=dry))
except Exception as e:
    traceback.print_exc()
    print("GAGAL:", e)
    sys.exit(1)
finally:
    if host:
        host.cleanup()
