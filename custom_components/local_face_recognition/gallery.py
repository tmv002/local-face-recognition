"""Persistent local gallery, atomic index maintenance and cosine decisions.

Only synthetic vectors appear in tests. No photographs or embeddings are logged
or returned by the UI listing helpers.
"""

from copy import deepcopy
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile
import threading
from uuid import uuid4

SCHEMA_VERSION = 1
CATEGORIES = (
    {"category_id": "known", "name": "Known"},
    {"category_id": "well_known", "name": "Well Known"},
)
CATEGORY_IDS = frozenset(item["category_id"] for item in CATEGORIES)
ENGINE_KEYS = (
    "engine_id", "model_version", "model_sha256", "preprocessing",
    "input_side", "vector_dim", "metric", "normalization",
)


class GalleryError(Exception):
    def __init__(self, code, message=None):
        super().__init__(message or code)
        self.code = code


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _canonical(document):
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _normalize(vector, dim=None):
    if isinstance(vector, (str, bytes)) or not isinstance(vector, (list, tuple)):
        raise ValueError("vector")
    values = []
    for value in vector:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("vector")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("vector")
        values.append(number)
    if dim is not None and len(values) != dim:
        raise ValueError("vector dimension")
    if len(values) < 2:
        raise ValueError("vector dimension")
    norm = math.sqrt(sum(value * value for value in values))
    if not math.isfinite(norm) or norm < 1e-9:
        raise ValueError("vector norm")
    return [value / norm for value in values]


def _unit(vector, dim, label="vector", tolerance=1e-4):
    if not isinstance(vector, list) or len(vector) != dim:
        raise GalleryError("gallery_corrupt", f"{label} shape")
    if any(isinstance(value, bool) or not isinstance(value, (int, float))
           or not math.isfinite(value) for value in vector):
        raise GalleryError("gallery_corrupt", f"{label} value")
    norm = math.sqrt(sum(value * value for value in vector))
    if abs(norm - 1.0) > tolerance:
        raise GalleryError("gallery_corrupt", f"{label} norm")


def _validate_engine(engine):
    if engine is None:
        return
    if not isinstance(engine, dict) or any(key not in engine for key in ENGINE_KEYS):
        raise GalleryError("gallery_corrupt", "engine metadata")
    if engine["engine_id"] != "retail0095" or engine["preprocessing"] != "retail0095-align128-bgr-v1" \
            or engine["input_side"] != 128 or engine["vector_dim"] != 256 \
            or engine["metric"] != "cosine_similarity" or engine["normalization"] != "l2" \
            or not isinstance(engine["model_version"], str) or not engine["model_version"] \
            or not isinstance(engine["model_sha256"], str) or len(engine["model_sha256"]) != 64:
        raise GalleryError("gallery_corrupt", "engine metadata")


def validate_document(document):
    if not isinstance(document, dict) or document.get("schema_version") != SCHEMA_VERSION:
        raise GalleryError("gallery_corrupt", "schema")
    if not isinstance(document.get("generation"), int) or document["generation"] < 1:
        raise GalleryError("gallery_corrupt", "generation")
    engine = document.get("engine")
    _validate_engine(engine)
    dim = 256
    if engine is not None:
        dim = engine["vector_dim"]
    if document.get("categories") != list(CATEGORIES):
        raise GalleryError("gallery_corrupt", "categories")
    people = document.get("people")
    if not isinstance(people, list):
        raise GalleryError("gallery_corrupt", "people")
    by_person = {}
    by_reference = {}
    for person in people:
        if not isinstance(person, dict) or set(person) != {
                "person_id", "name", "category_id", "enabled", "references"}:
            raise GalleryError("gallery_corrupt", "person fields")
        if not isinstance(person["person_id"], str) or person["person_id"] in by_person:
            raise GalleryError("gallery_corrupt", "person id")
        if not isinstance(person["name"], str) or not person["name"].strip():
            raise GalleryError("gallery_corrupt", "person name")
        if person["category_id"] not in CATEGORY_IDS or not isinstance(person["enabled"], bool):
            raise GalleryError("gallery_corrupt", "person category")
        references = person["references"]
        if not isinstance(references, list):
            raise GalleryError("gallery_corrupt", "references")
        for reference in references:
            if not isinstance(reference, dict) or set(reference) != {
                    "reference_id", "created_at", "vector"}:
                raise GalleryError("gallery_corrupt", "reference fields")
            if not isinstance(reference["reference_id"], str) or reference["reference_id"] in by_reference:
                raise GalleryError("gallery_corrupt", "reference id")
            if not isinstance(reference["created_at"], str) or not reference["created_at"]:
                raise GalleryError("gallery_corrupt", "reference time")
            _unit(reference["vector"], dim, "reference")
            by_person[person["person_id"]] = person
            by_reference[(person["person_id"], reference["reference_id"])] = reference["vector"]
    indexes = document.get("indexes")
    if not isinstance(indexes, dict) or set(indexes) != {"active", "backup"}:
        raise GalleryError("gallery_corrupt", "indexes")
    for name, generation in (("active", document["generation"]),
                             ("backup", document["generation"] - 1)):
        index = indexes[name]
        if not isinstance(index, dict) or set(index) != {"generation", "entries"}:
            raise GalleryError("gallery_corrupt", f"{name} index")
        if index["generation"] != generation or not isinstance(index["entries"], list):
            raise GalleryError("gallery_corrupt", f"{name} generation")
        seen = set()
        for entry in index["entries"]:
            if not isinstance(entry, dict) or set(entry) != {"person_id", "reference_id", "vector"}:
                raise GalleryError("gallery_corrupt", f"{name} entry")
            key = (entry["person_id"], entry["reference_id"])
            if key in seen or key not in by_reference:
                raise GalleryError("gallery_corrupt", f"{name} reference")
            seen.add(key)
            _unit(entry["vector"], dim, f"{name} entry")
            if entry["vector"] != by_reference[key]:
                raise GalleryError("gallery_corrupt", f"{name} vector")
        if name == "active":
            expected = {(person["person_id"], reference["reference_id"])
                        for person in people if person["enabled"]
                        for reference in person["references"]}
            if seen != expected:
                raise GalleryError("gallery_corrupt", "active coverage")
        else:
            allowed = set(by_reference)
            if not seen <= allowed:
                raise GalleryError("gallery_corrupt", "backup coverage")
    return document


def new_document(engine=None):
    document = {
        "schema_version": SCHEMA_VERSION,
        "generation": 1,
        "engine": deepcopy(engine) if engine is not None else None,
        "categories": deepcopy(list(CATEGORIES)),
        "people": [],
        "indexes": {
            "active": {"generation": 1, "entries": []},
            "backup": {"generation": 0, "entries": []},
        },
    }
    _validate_engine(document["engine"])
    return document


def _index_entries(people, *, enabled_only):
    return [
        {"person_id": person["person_id"], "reference_id": reference["reference_id"],
         "vector": list(reference["vector"])}
        for person in people if (person["enabled"] or not enabled_only)
        for reference in person["references"]
    ]


def _next_generation(document):
    """Advance generation while scrubbing removed/deleted biometric records."""
    new = deepcopy(document)
    new["generation"] = document["generation"] + 1
    allowed = {(person["person_id"], reference["reference_id"])
               for person in new["people"] for reference in person["references"]}
    old_active = [entry for entry in document["indexes"]["active"]["entries"]
                  if (entry["person_id"], entry["reference_id"]) in allowed]
    new["indexes"] = {
        "active": {"generation": new["generation"],
                   "entries": _index_entries(new["people"], enabled_only=True)},
        "backup": {"generation": new["generation"] - 1,
                   "entries": deepcopy(old_active)},
    }
    validate_document(new)
    return new


def public_person(person):
    return {
        "person_id": person["person_id"],
        "name": person["name"],
        "category_id": person["category_id"],
        "category_name": next(item["name"] for item in CATEGORIES
                              if item["category_id"] == person["category_id"]),
        "enabled": person["enabled"],
        "references": [
            {"reference_id": reference["reference_id"], "created_at": reference["created_at"]}
            for reference in person["references"]
        ],
    }


def public_listing(document):
    return [public_person(person) for person in document["people"]]


def score_people(people, vector, dim=256):
    probe = _normalize(vector, dim)
    scores = []
    for person in people:
        if not person.get("enabled") or not person.get("references"):
            continue
        references = [_normalize(reference["vector"], dim) for reference in person["references"]]
        if len(references) == 1:
            representative = references[0]
        else:
            summed = [sum(reference[i] for reference in references) for i in range(dim)]
            representative = _normalize(summed, dim)
        score = sum(a * b for a, b in zip(probe, representative))
        scores.append((max(-1.0, min(1.0, score)), person["person_id"]))
    scores.sort(key=lambda item: (-item[0], item[1]))
    return scores


def match_people(people, vector, threshold, margin=0.0, dim=256, *, ranking=None):
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) \
            or not math.isfinite(threshold) or not 0 < threshold <= 1:
        raise GalleryError("invalid_threshold")
    if isinstance(margin, bool) or not isinstance(margin, (int, float)) \
            or not math.isfinite(margin) or not 0 <= margin <= 1:
        raise GalleryError("invalid_margin")
    scores = score_people(people, vector, dim)
    if ranking is not None:
        ranking.extend(value for value, _ in scores[:2])
    if not scores:
        return {"person_id": None, "score": 0.0, "reason": "gallery_empty"}
    best_score, best_person = scores[0]
    second = scores[1][0] if len(scores) > 1 else None
    if best_score < threshold:
        return {"person_id": None, "score": best_score, "reason": "below_threshold"}
    if second is not None:
        gap = best_score - second
        if gap <= 0 or gap < margin:
            return {"person_id": None, "score": best_score, "reason": "ambiguous"}
    return {"person_id": best_person, "score": best_score, "reason": None}


class GalleryStore:
    """Atomic JSON store outside the integration directory."""

    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._document = None
        if self.path.exists():
            try:
                if self.path.is_symlink() or not self.path.is_file():
                    raise GalleryError("gallery_corrupt")
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                self._document = validate_document(loaded)
            except (OSError, ValueError, json.JSONDecodeError) as error:
                code = error.code if isinstance(error, GalleryError) else "gallery_corrupt"
                raise GalleryError(code) from error

    def _current(self):
        if self._document is None:
            self._document = new_document()
        return self._document

    def generation(self):
        with self._lock:
            return self._current()["generation"]

    def snapshot(self):
        with self._lock:
            return deepcopy(self._current())

    def engine_metadata(self):
        with self._lock:
            return deepcopy(self._current()["engine"])

    def listing(self):
        with self._lock:
            return public_listing(self._current())

    def _save(self, document):
        validate_document(document)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(document, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("ascii")
        fd, temporary = tempfile.mkstemp(prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent)
        try:
            os.chmod(temporary, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        except BaseException:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            raise
        self._document = deepcopy(document)

    def _require_engine(self, document, engine, *, required=False):
        if engine is None:
            if required:
                raise GalleryError("engine_mismatch")
            return document
        clean = {key: engine[key] for key in ENGINE_KEYS}
        _validate_engine(clean)
        if document["engine"] is None:
            updated = deepcopy(document)
            updated["engine"] = clean
            return updated
        if document["engine"] != clean:
            raise GalleryError("engine_mismatch")
        return document

    def create_person(self, name, category_id, engine=None):
        name = str(name or "").strip()
        if not name or len(name) > 80:
            raise GalleryError("invalid_name")
        if category_id not in CATEGORY_IDS:
            raise GalleryError("invalid_category")
        with self._lock:
            document = deepcopy(self._current())
            document = self._require_engine(document, engine)
            person = {
                "person_id": str(uuid4()),
                "name": name,
                "category_id": category_id,
                "enabled": True,
                "references": [],
            }
            document["people"].append(person)
            updated = _next_generation(document)
            self._save(updated)
            return public_person(person)

    def update_person(self, person_id, *, name=None, category_id=None, enabled=None, engine=None):
        with self._lock:
            document = deepcopy(self._current())
            document = self._require_engine(document, engine)
            person = self._find(document, person_id)
            if name is not None:
                name = str(name).strip()
                if not name or len(name) > 80:
                    raise GalleryError("invalid_name")
                person["name"] = name
            if category_id is not None:
                if category_id not in CATEGORY_IDS:
                    raise GalleryError("invalid_category")
                person["category_id"] = category_id
            if enabled is not None:
                if not isinstance(enabled, bool):
                    raise GalleryError("invalid_enabled")
                person["enabled"] = enabled
            updated = _next_generation(document)
            self._save(updated)
            return public_person(person)

    def delete_person(self, person_id):
        with self._lock:
            document = deepcopy(self._current())
            self._find(document, person_id)
            document["people"] = [person for person in document["people"]
                                  if person["person_id"] != person_id]
            updated = _next_generation(document)
            self._save(updated)
            return True

    def add_reference(self, person_id, vector, engine=None, *, reference_id=None, created_at=None):
        with self._lock:
            document = deepcopy(self._current())
            document = self._require_engine(document, engine, required=True)
            person = self._find(document, person_id)
            dim = document["engine"]["vector_dim"] if document["engine"] else 256
            normalized = _normalize(vector, dim)
            reference = {
                "reference_id": str(reference_id or uuid4()),
                "created_at": created_at or _utc(),
                "vector": [round(value, 12) for value in normalized],
            }
            # Normalize after rounding so validation tolerance is deterministic.
            norm = math.sqrt(sum(value * value for value in reference["vector"]))
            reference["vector"] = [value / norm for value in reference["vector"]]
            if any(item["reference_id"] == reference["reference_id"] for item in person["references"]):
                raise GalleryError("duplicate_reference")
            person["references"].append(reference)
            updated = _next_generation(document)
            self._save(updated)
            return {"reference_id": reference["reference_id"], "created_at": reference["created_at"]}

    def remove_reference(self, person_id, reference_id):
        with self._lock:
            document = deepcopy(self._current())
            person = self._find(document, person_id)
            remaining = [reference for reference in person["references"]
                         if reference["reference_id"] != reference_id]
            if len(remaining) == len(person["references"]):
                raise GalleryError("reference_not_found")
            person["references"] = remaining
            updated = _next_generation(document)
            self._save(updated)
            return True

    def match(self, vector, threshold, margin=0.0):
        with self._lock:
            document = self._current()
        dim = document["engine"]["vector_dim"] if document["engine"] else 256
        return match_people(document["people"], vector, threshold, margin, dim)

    @staticmethod
    def _find(document, person_id):
        for person in document["people"]:
            if person["person_id"] == person_id:
                return person
        raise GalleryError("person_not_found")
