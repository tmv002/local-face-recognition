"""Safe Home Assistant result payloads and event helpers."""

try:
    from .gallery import CATEGORIES
except ImportError:  # public unit tests import modules from the component directory
    from gallery import CATEGORIES

METRIC = "cosine_similarity"


def build_result(request, reply, document, *, count, elapsed_ms):
    """Build a public result without vectors, images or rejected identities."""
    base = {
        **request.metadata(),
        "schema_version": 1,
        "count": count,
        "status": "error",
        "width": reply.width,
        "height": reply.height,
        "elapsed_ms": int(elapsed_ms),
        "faces_count": len(reply.faces),
        "unknown_count": 0,
        "matches": [],
        "person_name": None,
        "category_id": None,
        "category_name": None,
        "score": None,
        "metric": METRIC,
        "correlation_id": str(request.request_id),
    }
    if reply.reason:
        base["reason"] = reply.reason
    if reply.diagnostic:
        base["status"] = "diagnostic_only"
        return base
    people = {person["person_id"]: person for person in (document or {}).get("people", [])}
    categories = {item["category_id"]: item["name"] for item in CATEGORIES}
    accepted = {}
    unknown = 0
    for face in reply.faces:
        if face.person_id is None:
            unknown += 1
            continue
        person_id = str(face.person_id)
        person = people.get(person_id)
        if person is None:
            # A reply naming a profile not present in the current gallery is
            # treated as an unresolved face, never as a stale identity.
            unknown += 1
            continue
        match = {
            "observation_id": str(face.observation_id),
            "person_id": person_id,
            "person_name": person["name"],
            "category_id": person["category_id"],
            "category_name": categories.get(person["category_id"], person["category_id"]),
            "score": round(float(face.score), 6),
            "metric": METRIC,
        }
        previous = accepted.get(person_id)
        if previous is None or match["score"] > previous["score"]:
            accepted[person_id] = match
    matches = list(accepted.values())
    base["matches"] = matches
    base["unknown_count"] = unknown
    if matches:
        base["status"] = "recognized"
        primary = matches[0]
        base["person_name"] = primary["person_name"]
        base["category_id"] = primary["category_id"]
        base["category_name"] = primary["category_name"]
        base["score"] = primary["score"]
    elif base["faces_count"] == 0:
        base["status"] = "nofaces"
    else:
        base["status"] = "unknown"
    return base


def error_result(request, count, reason, *, elapsed_ms=0, status="error"):
    return {
        **request.metadata(),
        "schema_version": 1,
        "count": count,
        "status": status,
        "width": None,
        "height": None,
        "elapsed_ms": int(elapsed_ms),
        "faces_count": 0,
        "unknown_count": 0,
        "matches": [],
        "person_name": None,
        "category_id": None,
        "category_name": None,
        "score": None,
        "metric": METRIC,
        "correlation_id": str(request.request_id),
        "reason": reason,
    }
