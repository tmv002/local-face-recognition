import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/local_face_recognition"))
import runtime
from runtime import RuntimeProblem


class RuntimeValidation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.runtime_dir = self.root / "runtime"
        (self.runtime_dir / "lib").mkdir(parents=True)
        self.files = {
            "lfr-engine": b"\x7fELF synthetic",
            "retail.onnx": b"synthetic model",
            "dynamic.onnx": b"synthetic detector",
            "lib/libtest.so.1": b"synthetic library",
        }
        for name, data in self.files.items():
            (self.runtime_dir / name).write_bytes(data)
        self.manifest = "".join(
            f"{runtime.sha256_file(self.runtime_dir / name)}  {name}\n"
            for name in sorted(self.files)).encode("ascii")
        (self.runtime_dir / "SHA256SUMS").write_bytes(self.manifest)
        self.info = {
            "schema_version": 1, "abi": "linux-x86_64-musl",
            "manifest_sha256": runtime.sha256_file(self.runtime_dir / "SHA256SUMS"),
            "engine": {
                "engine_id": "retail0095", "model_version": "intel-retail-0095-fp16",
                "model_sha256": runtime.sha256_file(self.runtime_dir / "retail.onnx"),
                "preprocessing": "retail0095-align128-bgr-v1",
                "input_side": 128, "vector_dim": 256,
                "metric": "cosine_similarity", "normalization": "l2",
            },
        }
        (self.root / "runtime.json").write_text(json.dumps(self.info), encoding="utf-8")

    def inspect(self):
        with patch.object(runtime, "detect_abi", return_value=True):
            return runtime.inspect_runtime(self.root)

    def test_valid_runtime(self):
        info = self.inspect()
        self.assertEqual(info.abi, "linux-x86_64-musl")
        self.assertEqual(info.engine["engine_id"], "retail0095")

    def test_unsupported_missing_and_integrity(self):
        with patch.object(runtime, "detect_abi", return_value=False):
            with self.assertRaises(RuntimeProblem) as caught:
                runtime.inspect_runtime(self.root)
        self.assertEqual(caught.exception.code, "unsupported_abi")
        (self.runtime_dir / "retail.onnx").write_bytes(b"changed")
        with self.assertRaises(RuntimeProblem) as caught:
            self.inspect()
        self.assertEqual(caught.exception.code, "integrity_error")
        (self.runtime_dir / "retail.onnx").write_bytes(self.files["retail.onnx"])
        (self.root / "runtime.json").write_text(json.dumps(
            dict(self.info, engine=dict(self.info["engine"], model_sha256="1" * 64))),
            encoding="utf-8")
        with self.assertRaises(RuntimeProblem) as caught:
            self.inspect()
        self.assertEqual(caught.exception.code, "model_mismatch")
        (self.root / "runtime.json").unlink()
        with self.assertRaises(RuntimeProblem) as caught:
            self.inspect()
        self.assertEqual(caught.exception.code, "runtime_missing")

    def test_manifest_paths_and_model_binding(self):
        (self.runtime_dir / "extra.bin").write_bytes(b"extra")
        with self.assertRaises(RuntimeProblem) as caught:
            self.inspect()
        self.assertEqual(caught.exception.code, "integrity_error")
        (self.runtime_dir / "extra.bin").unlink()
        info = json.loads((self.root / "runtime.json").read_text(encoding="utf-8"))
        info["abi"] = "linux-aarch64-musl"
        (self.root / "runtime.json").write_text(json.dumps(info), encoding="utf-8")
        with self.assertRaises(RuntimeProblem) as caught:
            self.inspect()
        self.assertEqual(caught.exception.code, "unsupported_abi")

    def test_executable_permission_repair_and_denial(self):
        engine = self.runtime_dir / "lfr-engine"
        engine.chmod(0o644)
        with patch.object(runtime.os, "access", side_effect=[False, True]) as access:
            with patch.object(Path, "chmod") as chmod:
                runtime.ensure_executable(self.runtime_dir)
                chmod.assert_called_once()
                self.assertEqual(access.call_count, 2)
        with patch.object(runtime.os, "access", return_value=False):
            with patch.object(Path, "chmod", side_effect=PermissionError("denied")):
                with self.assertRaises(RuntimeProblem) as caught:
                    runtime.ensure_executable(self.runtime_dir)
        self.assertEqual(caught.exception.code, "execution_denied")
