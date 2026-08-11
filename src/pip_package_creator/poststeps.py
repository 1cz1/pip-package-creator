"""Post-scaffold steps: git init, GitHub repo, editable install, build check.

Every step is a best-effort wrapper around an external command. Failures are
reported through the ``rich`` console but never crash the whole run — the
project files are already on disk at that point.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from rich.console import Console

COMMIT_MESSAGE = "Initial commit: scaffolded with pip-package-creator"


def _run(
    args: list[str],
    cwd: Path,
    console: Console,
    description: str,
) -> bool:
    """Run a subprocess, streaming nothing until it finishes.

    Returns True on success. On failure the captured stderr is printed.
    """
    console.print(f"  [bold]{description}...[/bold]")
    try:
        result = subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        console.print(f"    [red]! command not found: {args[0]}[/red]")
        return False
    except OSError as exc:
        console.print(f"    [red]! could not run {args[0]}: {exc}[/red]")
        return False

    if result.returncode == 0:
        console.print("    [green]ok[/green]")
        return True

    console.print(f"    [red]failed (exit {result.returncode})[/red]")
    tail = (result.stderr or result.stdout or "").strip()
    if tail:
        for line in tail.splitlines()[-6:]:
            console.print(f"    [dim]{line}[/dim]")
    return False


def init_git(project_dir: Path, console: Console) -> bool:
    """Initialize a git repository and create the initial commit."""
    if not shutil.which("git"):
        console.print("  [yellow]! git not found; skipping.[/yellow]")
        return False

    if not _run(["git", "init", "-b", "main"], project_dir, console, "Initializing git repository"):
        return False
    if not _run(["git", "add", "-A"], project_dir, console, "Staging files"):
        return False
    if not _run(
        ["git", "commit", "-m", COMMIT_MESSAGE], project_dir, console, "Creating initial commit"
    ):
        console.print(
            "    [yellow]! commit failed (often git user.name/user.email are not set).\n"
            '      Run `git config --global user.name "You"` and\n'
            '      `git config --global user.email "you@example.com"`, then commit again.[/yellow]'
        )
        return False
    return True


def create_github_repo(project_dir: Path, package_name: str, console: Console) -> bool:
    """Create a GitHub repository for the project and push the initial commit."""
    if not shutil.which("gh"):
        console.print("  [yellow]! GitHub CLI (gh) not found; skipping.[/yellow]")
        return False
    return _run(
        ["gh", "repo", "create", package_name, "--public", "--source", str(project_dir), "--push"],
        project_dir,
        console,
        "Creating GitHub repository and pushing",
    )


def editable_install(project_dir: Path, console: Console) -> bool:
    """Install the package in editable mode with dev extras."""
    return _run(
        [sys.executable, "-m", "pip", "install", "-e", ".[dev]"],
        project_dir,
        console,
        "Installing package in editable mode",
    )


def verify_build(project_dir: Path, console: Console) -> bool:
    """Build sdist + wheel with ``python -m build`` to prove the metadata works."""
    if not _ensure_build_module(console):
        console.print("  [yellow]! 'build' module not available; skipping build check.[/yellow]")
        return False
    return _run(
        [sys.executable, "-m", "build"],
        project_dir,
        console,
        "Building sdist and wheel",
    )


def _ensure_build_module(console: Console) -> bool:
    try:
        __import__("build")  # noqa: F401
        return True
    except ImportError:
        pass
    console.print("  [dim]  Installing 'build' module (needed to verify packaging)...[/dim]")
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "build"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return False
    try:
        __import__("build")
        return True
    except ImportError:
        return False
