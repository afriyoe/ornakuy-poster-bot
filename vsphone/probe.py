import os, sys, requests
sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone
vs = VSPhone(provider=os.environ.get("PROVIDER") or "vsphone")
pad = os.environ["PAD"]
os.makedirs("out", exist_ok=True)
u = vs.screenshot_url(pad)
open("out/layar.jpg", "wb").write(requests.get(u, timeout=60).content)
print(vs.shell(pad, "dumpsys window | grep -m1 mCurrentFocus; ps -A | grep -c uiautomator")[:500])
