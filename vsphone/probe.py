import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone
vs = VSPhone(provider=os.environ.get("PROVIDER") or "vsphone")
pad = os.environ["PAD"]
P = "com.ss.android.ugc.trill"
def sh(c): 
    out = vs.shell(pad, c); print("$", c[:120]); print(out[:3000]); print()
sh(f"ls /data/data/ | grep -E 'trill|musically'")
sh(f"cd /data/data/{P} && find . -type f -mmin -150 -size -3000k 2>/dev/null | grep -v -E 'cache/|/code_cache|\\.so$' | head -60")
sh(f"cd /data/data/{P} && grep -rlE 'aweme_id|item_id' --include=*.xml shared_prefs 2>/dev/null | head; grep -rhoE '\"?(aweme_id|item_id|awemeId)\"?[:=\" ]+7[0-9]{{18}}' shared_prefs databases files 2>/dev/null | sort | uniq -c | sort -rn | head -20")
sh(f"cd /data/data/{P} && ls databases | head -80")
