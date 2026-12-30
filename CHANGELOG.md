# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- 0.4.0 adds opt-in local scan history, annotated full frames, per-source retention and an administrator-only viewer.

### Fixed

- 0.3.1 bounds native pipe writes and shares the timeout across faces. It guards late results, gallery changes and failed platform unloads.

### Added

- 0.3.0 private prototype adds admin-only photo, folder and camera recognition tests with session controls and filtered CSV export.

- Functional prototype 0.2.0: Config/Options Flow for source, motion, ROI,
  YuNet 640/1280, economy/performance mode, engine mode, experimental threshold
  and candidate margin; v0.1.x entry migration; persistent local gallery with
  multiple references, normalized centroid matching, Known/Well Known
  categories and atomic profile/reference deletion; administrator-only LFR
  Gallery panel and websocket commands; native LFR2 worker adapter with
  correlation, timeouts, recovery and no-network operation; recognition
  outcomes, entities and events; Russian and English translations.
- Diagnostic 0.1.0 with UI setup, motion and manual capture, local validation and no retained frames.

- Repository scaffolding: base files, development rules (`AGENTS.md`),
  contributing and security policies, roadmap and directory structure.
- Placeholder for the Home Assistant integration
  (`custom_components/local_face_recognition/`), intentionally empty until
  implementation begins.

### Changed

- Documented the multi-agent workflow with git worktrees in
  `CONTRIBUTING.md`.

### Removed

- Nothing yet.
