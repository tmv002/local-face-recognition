"""Run in the offline HA image. Report runtime tags and installed modules only."""
import importlib.util
import json
import platform
from packaging.tags import sys_tags
print(json.dumps(dict(python=platform.python_version(),machine=platform.machine(),
    modules={k:importlib.util.find_spec(k) is not None for k in
             ("onnxruntime","cv2","dlib","face_recognition","numpy","PIL")},
    tags=[str(t) for t in sys_tags()])))
