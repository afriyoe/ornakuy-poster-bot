import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone
vs = VSPhone(provider=os.environ.get("PROVIDER") or "vsphone")
pad = os.environ["PAD"]
def sh(c):
    try: out = vs.shell(pad, c, timeout=60)
    except Exception as e: out = f"ERR {e}"
    print("$", c[:140]); print(out[:1500]); print()
sh("which curl wget toybox busybox; ls /system/bin | grep -iE 'curl|wget|nc$' ")
sh("curl -s -m 20 -A 'Mozilla/5.0' 'https://www.tikwm.com/api/user/posts?unique_id=dropfit.roblox&count=2' | head -c 700")
sh("curl -s -m 20 -A 'Mozilla/5.0' 'https://www.tiktok.com/oembed?url=https://www.tiktok.com/@dropfit.roblox' | head -c 400")
