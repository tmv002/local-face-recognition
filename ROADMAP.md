# Roadmap

High-level plan for Local Face Recognition. Internal implementation details,
production specifics and owner decisions are tracked outside this public
repository.

## Milestones

- **M0 — Foundations (current).** Repository, development rules, CI/CD
  skeleton, environment for shared development and testing.
- **M1 — Integration core.** Config flow, camera/motion trigger, series
  orchestration, local recognition engine integration, entities and events.
- **M2 — Recognition engine.** Choose and integrate a locally runnable
  engine that installs on the supported Home Assistant image.
- **M3 — Gallery & archive.** Managed gallery, reference management, optional
  archive with TTL/quota, privacy controls.
- **M4 — MQTT compatibility.** Optional compatibility mode for migrating from
  the legacy service, with retained-message and validation fixes.
- **M5 — Automations & security.** Door-lock allowlist, notifications and
  sound automation, replay/spoof protection.
- **M6 — Delivery.** Home Assistant Marketplace packaging, release process,
  installation/upgrade/rollback validation.

Each milestone is detailed in `docs/adr/` as decisions are made, and the
corresponding contracts live in `docs/contracts/`.
