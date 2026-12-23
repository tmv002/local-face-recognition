"""Inspect published wheel names only. No package installation."""
import json
import sys
import urllib.request
from packaging.utils import parse_wheel_filename
info = json.load(sys.stdin)
tags = set(info.pop("tags"))
print("Platform",info)
for name in ("onnxruntime","opencv-python-headless","dlib","face-recognition","numpy"):
    try:
        with urllib.request.urlopen("https://pypi.org/pypi/"+name+"/json", timeout=12) as f:
            meta = json.load(f)
        matches = [x["filename"] for x in meta["urls"] if not x["yanked"]
                   and x["filename"].endswith(".whl") and
                   any(str(t) in tags for t in parse_wheel_filename(x["filename"])[3])]
        print("Wheel", name, meta["info"]["version"], matches or "NO_MATCH")
    except Exception as exc:
        print("Wheel", name, "UNKNOWN", type(exc).__name__)
