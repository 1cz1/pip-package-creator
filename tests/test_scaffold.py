"""Tests for the scaffold engine: rendering, atomicity, and output structure."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pip_package_creator.scaffold import (
    ProjectSpec,
    render_project_files,
    scaffold_project,
    spec_from_answers,
)

MINIMAL = {
    "package_name": "sample-pkg",
    "author_name": "Jane Doe",
    "author_email": "jane@example.com",
    "license_key": "MIT",
    "python_requires": ">=3.9",
    "build_backend": "setuptools",
    "use_src_layout": True,
}


def test_spec_from_answers_filters_unknown_keys() -> None:
    spec = spec_from_answers({**MINIMAL, "bogus_key": 123, "another": "x"})
    assert spec.package_name == "sample-pkg"
    assert not hasattr(spec, "bogus_key")


def test_spec_defaults_are_sensible() -> None:
    spec = ProjectSpec(package_name="abc", author_name="A", author_email="a@b.co")
    assert spec.module_name == "abc"
    assert spec.version == "0.1.0"
    assert spec.include_ruff is True
    assert spec.include_pytest is True
    assert spec.description


def test_incomplete_spec_raises() -> None:
    with pytest.raises(ValueError):
        render_project_files(ProjectSpec(package_name="abc"))


@pytest.mark.parametrize("backend", ["setuptools", "hatchling"])
def test_render_produces_core_files(backend: str) -> None:
    spec = spec_from_answers({**MINIMAL, "build_backend": backend})
    files = {rel.as_posix(): content for rel, content in render_project_files(spec)}
    for expected in [
        "pyproject.toml",
        "README.md",
        "LICENSE",
        ".gitignore",
        "CHANGELOG.md",
        "src/sample_pkg/__init__.py",
        "src/sample_pkg/_version.py",
        "src/sample_pkg/py.typed",
        "src/sample_pkg/core.py",
        "tests/test_core.py",
        ".github/workflows/ci.yml",
        ".github/workflows/publish.yml",
    ]:
        assert expected in files, f"missing {expected}"
    assert "0.1.0" in files["src/sample_pkg/_version.py"]


def test_optional_files_are_skipped_when_disabled() -> None:
    answers = {
        **MINIMAL,
        "include_ci": False,
        "include_publish": False,
        "include_pre_commit": False,
        "include_docs": False,
        "include_cli_entry_point": False,
        "include_mypy": False,
        "include_ruff": False,
    }
    spec = spec_from_answers(answers)
    files = {rel.as_posix() for rel, _ in render_project_files(spec)}
    assert ".github/workflows/ci.yml" not in files
    assert ".pre-commit-config.yaml" not in files
    assert "src/sample_pkg/cli.py" not in files


def test_flat_layout_places_package_at_root() -> None:
    spec = spec_from_answers({**MINIMAL, "use_src_layout": False})
    files = {rel.as_posix() for rel, _ in render_project_files(spec)}
    assert "sample_pkg/__init__.py" in files
    assert "src/sample_pkg/__init__.py" not in files


def test_license_placeholder_substitution() -> None:
    spec = spec_from_answers(
        {
            **MINIMAL,
            "author_name": "Jane Doe",
            "year": "2026",
            "license_key": "MIT",
        }
    )
    files = dict(render_project_files(spec))
    license_text = files[Path("LICENSE")]
    assert "Copyright (c) 2026 Jane Doe" in license_text


def test_pyproject_has_valid_metadata(tmp_path: Path) -> None:
    spec = spec_from_answers({**MINIMAL, "dependencies": ["requests>=2.31"]})
    files = dict(render_project_files(spec))
    pyproject = files[Path("pyproject.toml")]
    assert 'name = "sample-pkg"' in pyproject
    assert "requests>=2.31" in pyproject
    assert 'dynamic = ["version"]' in pyproject


def test_scaffold_creates_files_on_disk(tmp_path: Path) -> None:
    spec = spec_from_answers(MINIMAL)
    project_dir, created = scaffold_project(spec, str(tmp_path))
    assert project_dir == tmp_path / "sample-pkg"
    assert project_dir.is_dir()
    assert (project_dir / "pyproject.toml").is_file()
    assert len(created) >= 10


def test_scaffold_raises_when_exists(tmp_path: Path) -> None:
    spec = spec_from_answers(MINIMAL)
    scaffold_project(spec, str(tmp_path))
    with pytest.raises(FileExistsError):
        scaffold_project(spec, str(tmp_path))


def test_scaffold_overwrite_cleans_old_files(tmp_path: Path) -> None:
    spec = spec_from_answers(MINIMAL)
    scaffold_project(spec, str(tmp_path))
    stale = tmp_path / "sample-pkg" / "STALE_MARKER.txt"
    stale.write_text("old", encoding="utf-8")
    scaffold_project(spec, str(tmp_path), overwrite=True)
    assert not stale.exists()
    assert (tmp_path / "sample-pkg" / "pyproject.toml").exists()


def test_all_rendered_yaml_has_no_undetected_jinja_tokens(tmp_path: Path) -> None:
    """Sanity check: nothing with literal `{%` survives rendering.

    GitHub Actions expressions legitimately use ``${{ ... }}`` inside
    ``.github`` files, so the ``{{`` check only applies outside of them.
    """
    spec = spec_from_answers(MINIMAL)
    for rel, content in render_project_files(spec):
        assert "{%" not in content, rel
        if ".github" not in rel.parts and rel.suffix in {".yml", ".yaml", ".toml", ".py", ".md"}:
            assert "{{" not in content, rel


def test_generated_pyproject_parses_as_toml(tmp_path: Path) -> None:
    import tomllib

    spec = spec_from_answers({**MINIMAL, "build_backend": "hatchling"})
    files = dict(render_project_files(spec))
    data = tomllib.loads(files[Path("pyproject.toml")])
    assert data["project"]["name"] == "sample-pkg"
    assert data["project"]["requires-python"] == ">=3.9"
    assert data["build-system"]["build-backend"] == "hatchling.build"


def test_gitignore_is_rendered_not_a_template(tmp_path: Path) -> None:
    spec = spec_from_answers(MINIMAL)
    files = dict(render_project_files(spec))
    assert "__pycache__/" in files[Path(".gitignore")]
    assert re.search(r"^\.venv$", files[Path(".gitignore")], re.MULTILINE)
