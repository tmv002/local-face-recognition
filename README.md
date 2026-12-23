# Local Face Recognition

Local face recognition integration for Home Assistant.

## Status

Version 0.1.0 is a diagnostic prototype. It checks camera and image
acquisition without detecting or identifying people. See [setup and privacy](docs/prototype.md).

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
