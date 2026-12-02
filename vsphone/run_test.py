"""Tes posting 1 HP (default DRY RUN). Screenshot + dump layar disimpan di folder out/."""
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone  # noqa: E402
from tiktok import TikTokPoster  # noqa: E402

pad = os.environ["PAD"].strip()
url = os.environ["VIDEO_URL"].strip()
caption = os.environ.get("CAPTION") or "Tes ORNA KUY #roblox"
dry = os.environ.get("DRY_RUN", "true").lower() != "false"

p = TikTokPoster(VSPhone(), pad, "out")
print(f"HP {pad} · layar {p.w}x{p.h} · {'DRY RUN' if dry else 'POSTING SUNGGUHAN'}")
try:
    print("HASIL:", p.post(url, caption, dry_run=dry))
except Exception as e:
    traceback.print_exc()
    print("GAGAL:", e)
    sys.exit(1)
