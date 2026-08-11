# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Interactive TUI wizard that collects everything a PyPI package needs.
- Validation of package name (PEP 508 / PEP 503), version, email, and Python requires.
- Live PyPI availability check for the chosen package name (offline-safe).
- Scaffolds production-ready projects with **setuptools** or **hatchling** backends.
- Embedded full license texts: MIT, Apache-2.0, BSD-3-Clause, GPL-3.0-only,
  LGPL-3.0-only, ISC, MPL-2.0, CC0-1.0.
- Optional tooling: ruff, mypy, pytest, coverage, pre-commit.
- GitHub Actions workflows: CI (lint + test) and automatic PyPI publishing on tags.
- Optional mkdocs documentation scaffold and console-script entry point.
- Post-scaffold steps: git init + initial commit, optional GitHub repo creation
  via the GitHub CLI, optional editable install and `python -m build` verification.
- Non-interactive mode via `pypkg --answers <file.json>` for scripting.
- Rich final summary with next steps.
- CI workflow for this project (lint, format, type-check, tests on 3.9-3.13).

### Changed
- **TUI polish**: consistent styling and markers across all prompts, section
  headers, inline instructions, and input normalization.
- **Author pre-fill**: name and email now default to your `git config`
  values, so you usually just press Enter.
- **Review & edit loop**: a summary table with a menu to change any answer
  before scaffolding (or abort cleanly via Ctrl+C).
- **Smarter skips**: build-verification and git prompts are skipped when the
  required tools are unavailable.
- Project metadata now credits **1cz1** and points at the `1cz1` GitHub URLs.
- README rewritten for beginners with the one-line `pipx` install and links
  to the official packaging docs.
