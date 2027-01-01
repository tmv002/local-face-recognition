# Local Face Recognition

Local face recognition integration for Home Assistant.

## Status

Version 0.4.0 is a functional private-test prototype. Diagnostic mode keeps
the 0.1 acquisition checks; native mode adds local YuNet detection, Intel
Retail 0095 embeddings, a persistent administrator-managed gallery, manual
and motion-triggered recognition, and explicit Home Assistant results. The
public package contains no model weights or native runtime; native mode
requires a separately assembled private runtime. See [setup and privacy](docs/prototype.md).

Planned distribution channel: **Home Assistant Marketplace**.

> The repository is prepared to become public and Marketplace-compatible.
> Until explicitly approved, no internal project material is published here.

## Features (planned)

- Local, on-device face recognition for Home Assistant cameras.
- Optional MQTT compatibility mode for migrating from the legacy service.
- Configurable series, early-stop, gallery management and archive.
- Fully local, privacy-preserving by default (no photos/biometrics in
  logs, state or diagnostics).

## Repository layout

- `custom_components/local_face_recognition/` — the integration source
  (diagnostic prototype).
- `tests/` — automated tests.
- `docs/` — public documentation; `docs/adr/` — architecture decision
  records; `docs/contracts/` — interfaces/contracts.
- `scripts/`, `dev/` — development and local tooling.
- `.github/` — CI/CD workflows and issue templates.

## Development

See [`AGENTS.md`](AGENTS.md) for the rules all contributors and AI agents
must follow, and [`CONTRIBUTING.md`](CONTRIBUTING.md) for the workflow.

## License

Not yet chosen — a license decision is pending from the project owner.
Do not reuse or redistribute without the owner's approval.

### 0.4.1 · Camera series

Use any Home Assistant automation trigger with the action below. Select a
configured source. Automatic motion can stay off. Omit optional fields to use
the entry options. The existing scan button and scan action take one frame.

```yaml
triggers:
  - trigger: time_pattern
    seconds: "/1"
actions:
  - action: local_face_recognition.scan_series
    data:
      source: camera.front_door
      delay_seconds: 0
      frame_count: 1
mode: single
max_exceeded: silent
```

For motion, native defaults are a 1 s delay, up to 10 frames spaced at least
600 ms apart, two distinct encoded frames per person and early stop. Set one
frame for single confirmation. Acquisition has a 15 s budget after the delay.
Busy calls are skipped. The built-in motion listener has a 10 s cooldown.
One completion per series, at most one recognition per confirmed person.
History shows per-frame decisions grouped by series within each page.
Repeated identical image bytes cannot supply additional votes.
