import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone
from tiktok import TikTokPoster, HpDipakai
vs = VSPhone(provider=os.environ.get("PROVIDER") or "vsphone")
p = TikTokPoster(vs, os.environ["PAD"], "out")
for i in range(2):
    try:
        p.check_idle(); print("idle OK, guard_since", p.guard_since)
        p.guard(); print("guard OK")
        p.sh("input keyevent 3"); print("tap HOME OK (bot)")
    except HpDipakai as e:
        print("HpDipakai:", e)
print(p.sh("cat /data/local/tmp/orna_bt"))
