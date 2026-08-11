"""Tests for the wizard's helper functions (git identity, review formatting)."""

from __future__ import annotations

from pip_package_creator.wizard import (
    _FIELD_LABELS,
    _format_value,
    _git_config,
    _git_identity,
    _strip,
)


def test_git_config_reads_real_key_or_none() -> None:
    name = _git_config("user.name")
    assert name is None or isinstance(name, str)


def test_git_config_unknown_key_returns_none() -> None:
    assert _git_config("pip-package-creator.not.a.real.key") is None


def test_git_identity_returns_name_and_email() -> None:
    identity = _git_identity()
    assert set(identity) == {"name", "email"}
    assert isinstance(identity["name"], str)
    assert isinstance(identity["email"], str)


def test_strip_normalizes_input() -> None:
    assert _strip("  hello  ") == "hello"
    assert _strip(123) == "123"


def test_format_value() -> None:
    assert _format_value(True) == "yes"
    assert _format_value(False) == "no"
    assert _format_value(["a", "b"]) == "a, b"
    assert _format_value([]) == "none"
    assert _format_value("0.1.0") == "0.1.0"


def test_field_labels_cover_scaffold_keys() -> None:
    labels = dict(_FIELD_LABELS)
    for key in (
        "package_name",
        "version",
        "description",
        "author_name",
        "author_email",
        "license_key",
        "python_requires",
        "build_backend",
        "dependencies",
        "tools",
        "include_ci",
        "include_publish",
        "use_src_layout",
        "git_init",
        "create_github_repo",
        "editable_install",
        "verify_build",
    ):
        assert key in labels
