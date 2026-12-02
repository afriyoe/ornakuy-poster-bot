import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone
from tiktok import TikTokPoster
p = TikTokPoster(VSPhone(provider=os.environ.get("PROVIDER") or "vsphone"), os.environ["PAD"], "out")
try:
    print("LINK:", p.latest_link())
except Exception as e:
    print("GAGAL:", e)
