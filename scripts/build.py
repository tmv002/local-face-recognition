from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import hashlib

folder=Path("custom_components/local_face_recognition")
with ZipFile("lfr.zip","w") as z:
    for f in sorted(folder.rglob("*")):
        if f.is_file() and f.suffix in {".py",".json",".yaml",".js"}:
            name=ZipInfo(f.as_posix())
            name.external_attr=0o100644 << 16
            z.writestr(name,f.read_bytes(),compress_type=ZIP_DEFLATED)
Path("lfr.zip.sha256").write_text(hashlib.sha256(Path("lfr.zip").read_bytes()).hexdigest()+"  lfr.zip\n")
