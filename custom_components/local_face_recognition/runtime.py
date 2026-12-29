"""Private runtime layout, manifest and platform validation."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat

REQUIRED_FILES = {"lfr-engine", "retail.onnx", "dynamic.onnx"}
ABI = "linux-x86_64-musl"


class RuntimeProblem(Exception):
    def __init__(self, code, message=None):
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class RuntimeInfo:
    root: Path
    runtime_dir: Path
    abi: str
    manifest_sha256: str
    engine: dict


def sha256_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def detect_abi():
    return platform.machine() == "x86_64" and Path("/lib/ld-musl-x86_64.so.1").is_file()


def _engine_checks(engine):
    if not isinstance(engine, dict):
        raise RuntimeProblem("runtime_invalid")
    required = {
        "engine_id": "retail0095",
        "preprocessing": "retail0095-align128-bgr-v1",
        "input_side": 128,
        "vector_dim": 256,
        "metric": "cosine_similarity",
        "normalization": "l2",
    }
    for key, value in required.items():
        if engine.get(key) != value:
            raise RuntimeProblem("model_mismatch")
    if not isinstance(engine.get("model_version"), str) or not engine["model_version"]:
        raise RuntimeProblem("runtime_invalid")
    digest = engine.get("model_sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise RuntimeProblem("runtime_invalid")
    return {key: engine[key] for key in (
        "engine_id", "model_version", "model_sha256", "preprocessing",
        "input_side", "vector_dim", "metric", "normalization")}


def inspect_runtime(root=None):
    root = Path(root) if root is not None else Path(__file__).resolve().parent
    if not detect_abi():
        raise RuntimeProblem("unsupported_abi")
    info_path = root / "runtime.json"
    runtime_dir = root / "runtime"
    if info_path.is_symlink() or runtime_dir.is_symlink() \
            or not info_path.is_file() or not runtime_dir.is_dir():
        raise RuntimeProblem("runtime_missing")
    try:
        document = json.loads(info_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        raise RuntimeProblem("runtime_invalid") from error
    if not isinstance(document, dict) or document.get("schema_version") != 1 \
            or document.get("abi") != ABI:
        raise RuntimeProblem("unsupported_abi" if isinstance(document, dict)
                             and document.get("abi") not in (None, ABI) else "runtime_invalid")
    manifest_sha = document.get("manifest_sha256")
    if not isinstance(manifest_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", manifest_sha):
        raise RuntimeProblem("runtime_invalid")
    engine = _engine_checks(document.get("engine"))
    manifest = runtime_dir / "SHA256SUMS"
    if manifest.is_symlink() or not manifest.is_file() or sha256_file(manifest) != manifest_sha:
        raise RuntimeProblem("integrity_error")
    expected = {}
    try:
        lines = manifest.read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeError) as error:
        raise RuntimeProblem("integrity_error") from error
    for line in lines:
        match = re.fullmatch(r"([0-9a-f]{64})  ((?:lib/)?[A-Za-z0-9._+-]+)", line)
        if not match:
            raise RuntimeProblem("integrity_error")
        digest, name = match.groups()
        if name in expected or name == "SHA256SUMS" \
                or any(part in (".", "..") for part in name.split("/")):
            raise RuntimeProblem("integrity_error")
        expected[name] = digest
    if not REQUIRED_FILES <= expected.keys():
        raise RuntimeProblem("integrity_error")
    actual = set()
    for path in runtime_dir.rglob("*"):
        if path.is_dir():
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(runtime_dir.resolve()):
            raise RuntimeProblem("integrity_error")
        name = path.relative_to(runtime_dir).as_posix()
        if name == "SHA256SUMS":
            continue
        actual.add(name)
        if name not in expected or sha256_file(path) != expected[name]:
            raise RuntimeProblem("integrity_error")
    if actual != expected.keys() - {"SHA256SUMS"}:
        raise RuntimeProblem("integrity_error")
    retail = runtime_dir / "retail.onnx"
    if sha256_file(retail) != engine["model_sha256"]:
        raise RuntimeProblem("model_mismatch")
    return RuntimeInfo(root=root, runtime_dir=runtime_dir, abi=ABI,
                       manifest_sha256=manifest_sha, engine=engine)


def ensure_executable(runtime_dir):
    runtime_dir = Path(runtime_dir)
    engine = runtime_dir / "lfr-engine"
    if engine.is_symlink() or not engine.is_file():
        raise RuntimeProblem("runtime_missing")
    if not os.access(engine, os.X_OK):
        try:
            mode = stat.S_IMODE(engine.stat().st_mode)
            engine.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError as error:
            raise RuntimeProblem("execution_denied") from error
    if not os.access(engine, os.X_OK):
        raise RuntimeProblem("execution_denied")
    return engine
