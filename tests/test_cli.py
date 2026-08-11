"""End-to-end tests of the CLI entry point (non-interactive path)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from pip_package_creator.cli import app

runner = CliRunner()


def _write_answers(tmp_path: Path, **overrides) -> Path:
    answers = {
        "package_name": "cli-pkg",
        "author_name": "Ada Lovelace",
        "author_email": "ada@example.com",
        "description": "Created by the CLI test.",
        "build_backend": "setuptools",
        "python_requires": ">=3.9",
        "git_init": False,
        "create_github_repo": False,
        "editable_install": False,
        "verify_build": False,
    }
    answers.update(overrides)
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(answers), encoding="utf-8")
    return path


def test_version_flag() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "pip-package-creator" in result.stdout


def test_list_licenses_flag() -> None:
    result = runner.invoke(app, ["--list-licenses"])
    assert result.exit_code == 0
    for key in ("MIT", "Apache-2.0", "BSD-3-Clause", "GPL-3.0-only", "ISC"):
        assert key in result.stdout


def test_noninteractive_scaffold(tmp_path: Path) -> None:
    answers = _write_answers(tmp_path)
    result = runner.invoke(
        app,
        ["--answers", str(answers), "--output-dir", str(tmp_path), "--skip-pypi-check"],
    )
    assert result.exit_code == 0, result.output
    project = tmp_path / "cli-pkg"
    assert (project / "pyproject.toml").exists()
    assert (project / "src" / "cli_pkg" / "__init__.py").exists()
    assert (project / "LICENSE").exists()


def test_incomplete_answers_fail_gracefully(tmp_path: Path) -> None:
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"package_name": "partial"}), encoding="utf-8")
    result = runner.invoke(app, ["--answers", str(answers), "--skip-pypi-check"])
    assert result.exit_code == 1
    assert "Incomplete answers" in result.stdout


def test_bad_json_answers_fail_gracefully(tmp_path: Path) -> None:
    answers = tmp_path / "answers.json"
    answers.write_text("{not json", encoding="utf-8")
    result = runner.invoke(app, ["--answers", str(answers)])
    assert result.exit_code == 1
    assert "Invalid JSON" in result.stdout


def test_existing_project_aborts_noninteractively(tmp_path: Path) -> None:
    answers = _write_answers(tmp_path)
    (tmp_path / "cli-pkg").mkdir()
    (tmp_path / "cli-pkg" / "existing.txt").write_text("keep", encoding="utf-8")
    result = runner.invoke(
        app,
        ["--answers", str(answers), "--output-dir", str(tmp_path), "--skip-pypi-check"],
    )
    assert result.exit_code == 1
    assert "already exists" in result.stdout
