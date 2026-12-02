import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone
pad = os.environ["PAD"]; vs = VSPhone(provider=os.environ.get("PROVIDER") or "vsphone")
for cmd in ["service call clipboard 2 s16 com.android.shell i32 0 2>&1 | head -6",
            "service call clipboard 2 s16 com.android.shell s16 null i32 0 2>&1 | head -6",
            "service call clipboard 2 s16 com.android.shell s16 '' i32 0 2>&1 | head -6",
            "service list | grep -i clip"]:
    print("$", cmd); print(vs.shell(pad, cmd)[:600])
