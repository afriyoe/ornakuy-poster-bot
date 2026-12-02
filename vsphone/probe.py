import os, sys, json
sys.path.insert(0, os.path.dirname(__file__))
from client import VSPhone
vs = VSPhone(provider=os.environ.get("PROVIDER") or "vsphone")
pad = os.environ["PAD"]
print(json.dumps(vs.file_task_detail([1578577465, 1578626462]), ensure_ascii=False)[:1500])
print(vs.shell(pad, "ls -la /sdcard/DCIM/Camera | tail -15; df -h /sdcard | tail -1")[:1500])
