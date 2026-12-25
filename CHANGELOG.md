# Changelog

All notable changes to this package will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## 0.14.0 — 2026-12-25

### Changed
- **The `yoker` distribution becomes the top-level aggregating package**:
  it no longer contains the framework's source. Installing `yoker` installs
  `yoker-core ~= 0.14.0` — a transparent, name-based pass-through. The
  import package (`yoker`), console script (`yoker` — provided by
  yoker-core), and user-visible behavior are unchanged; `uvx yoker` works
  exactly as before.
- This repository is repurposed as the **program-management home** for the
  yoker ecosystem (ecosystem map, standards master, decision log).

### Added
- Extras forwarding: `yoker[docs]` and `yoker[magic]` resolve into the
  corresponding yoker-core extras. Satellite extras will follow as
  satellites are extracted.

## Historical note

Versions up to and including 0.13.0 were the SDK's monolithic releases
(history preserved in this repository's git log and in the
[yoker-core](https://github.com/christophevg/yoker-core) fork).
