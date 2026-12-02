import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone
pad = os.environ["PAD"]; vs = VSPhone(provider=os.environ.get("PROVIDER") or "vsphone")
for cmd in ["id", "getprop ro.build.version.release", "cmd clipboard 2>&1 | head -3",
            "service call clipboard 2 s16 com.android.shell 2>&1 | head -8",
            "am broadcast -a clipper.get 2>&1 | head -2"]:
    print("$", cmd); print(vs.shell(pad, cmd)[:600])
