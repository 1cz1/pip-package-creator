"""Interactive TUI wizard built on InquirerPy.

Every prompt validates the answer before accepting it, and smart defaults let
the user press Enter to accept the recommended choice. Author name and email
are pre-filled from the machine's git configuration, and a final review screen
lets you change any answer before the project is scaffolded.

The wizard returns a plain dict of answers so the non-interactive path can
reuse it without any UI.
"""

from __future__ import annotations

import subprocess
from typing import Callable, cast

from InquirerPy import get_style, inquirer
from InquirerPy.base.control import Choice
from rich.console import Console
from rich.rule import Rule
from rich.table import Table

from .checks import check_pypi_availability, detect_environment
from .validators import (
    license_choices,
    validate_dependency_spec,
    validate_email,
    validate_package_name,
    validate_version,
)

console = Console()

Validator = Callable[[str], tuple[bool, str]]

# Shared, consistent look across every prompt. style_override=False keeps the
# InquirerPy defaults and only tunes the bits below.
STYLE = get_style(
    {
        "questionmark": "#e5c07b",
        "answermark": "#98c379",
        "answer": "#61afef",
        "input": "#d7d7d7",
        "instruction": "#5c6370",
        "pointer": "#61afef",
        "checkbox": "#98c379",
        "validator": "#e06c75",
        "skipped": "#5c6370",
    },
    style_override=False,
)

_QMARK = "?"
_AMARK = "✓"


def _ok(validate: Validator) -> Callable[[str], bool]:
    """Adapt a ``(ok, message)`` validator to InquirerPy's bool validator."""
    return lambda value: validate(value)[0]


def _not_empty(value: str) -> bool:
    return bool(value and value.strip())


def _strip(value: object) -> str:
    return str(value).strip()


def _section(title: str) -> None:
    console.print()
    console.print(Rule(f"[bold cyan]{title}[/bold cyan]", style="cyan"))


# ---------------------------------------------------------------------------
# Git-aware defaults
# ---------------------------------------------------------------------------


def _git_config(key: str) -> str | None:
    """Read a single git config value (e.g. ``user.name``).

    Returns ``None`` when git is missing, the key is unset, or the call fails.
    """
    try:
        result = subprocess.run(
            ["git", "config", "--get", key],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = result.stdout.strip()
    return value or None


def _git_identity() -> dict[str, str]:
    """Best-effort author defaults taken from the machine's git config."""
    return {
        "name": _git_config("user.name") or "",
        "email": _git_config("user.email") or "",
    }


# ---------------------------------------------------------------------------
# Individual field prompts (each can be re-asked on its own from the review)
# ---------------------------------------------------------------------------


def _ask_confirm(message: str, previous: object = True) -> bool:
    return bool(
        inquirer.confirm(
            message=message,
            default=bool(previous),
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
        ).execute()
    )


def _ask_package_name(previous: str, skip_prompt: bool = False) -> str:
    """Ask for the package name with a live PyPI availability check."""
    if skip_prompt and previous:
        return previous
    while True:
        answer = inquirer.text(
            message="Package name (as it will appear on PyPI):",
            instruction="lowercase letters, digits, hyphens, dots, underscores",
            default=previous or "",
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
            validate=_ok(validate_package_name),
            invalid_message="Not a valid PyPI package name.",
            filter=_strip,
        ).execute()
        name = _strip(answer)
        if name == previous and previous:
            return name
        availability, error = check_pypi_availability(name)
        if availability is None:
            console.print(
                f"[yellow]  ![/yellow] Could not verify availability on PyPI ({error}). "
                "Continuing with the local check."
            )
            return name
        if availability:
            console.print(f"[green]  ok[/green] '{name}' is available on PyPI.")
            return name
        console.print(f"[red]  ![/red] {error}")
        reuse = inquirer.confirm(
            message="The name is taken on PyPI. Use it anyway?",
            default=False,
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
        ).execute()
        if reuse:
            return name


def _ask_version(previous: str) -> str:
    return _strip(
        inquirer.text(
            message="Initial version:",
            default=previous or "0.1.0",
            instruction="Any valid PEP 440 version, e.g. 0.1.0 or 1.2.3rc1",
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
            validate=_ok(validate_version),
            invalid_message="Not a valid PEP 440 version.",
            filter=_strip,
        ).execute()
    )


def _ask_description(previous: str, package_name: str) -> str:
    return _strip(
        inquirer.text(
            message="One-line description:",
            default=previous or f"A Python package named {package_name}.",
            instruction="Shown on your PyPI project page.",
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
            validate=_not_empty,
            invalid_message="Please give the project a short description.",
            filter=_strip,
        ).execute()
    )


def _ask_author_name(previous: str, git_name: str) -> str:
    return _strip(
        inquirer.text(
            message="Author name:",
            default=previous or git_name,
            instruction="Used in the package metadata and the LICENSE file.",
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
            validate=_not_empty,
            invalid_message="Author name is required for PyPI metadata.",
            filter=_strip,
        ).execute()
    )


def _ask_author_email(previous: str, git_email: str) -> str:
    return _strip(
        inquirer.text(
            message="Author email:",
            default=previous or git_email,
            instruction="Used in the package metadata and the LICENSE file.",
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
            validate=_ok(validate_email),
            invalid_message="That does not look like a valid email address.",
            filter=_strip,
        ).execute()
    )


def _ask_license(previous: str) -> str:
    choices = license_choices()
    default = next((c for c in choices if c.startswith(previous + " ")), choices[0])
    label = inquirer.select(
        message="License:",
        choices=choices,
        default=default,
        instruction="Pick the license for your package (↑/↓ to move, Enter to select).",
        qmark=_QMARK,
        amark=_AMARK,
        style=STYLE,
    ).execute()
    return str(label).split(" (")[0]


def _ask_python_requires(previous: str) -> str:
    choices = [">=3.8", ">=3.9", ">=3.10", ">=3.11", ">=3.12", ">=3.13"]
    default = previous if previous in choices else ">=3.9"
    return str(
        inquirer.select(
            message="Minimum supported Python version:",
            choices=choices,
            default=default,
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
        ).execute()
    )


def _ask_build_backend(previous: str) -> str:
    return str(
        inquirer.select(
            message="Build backend:",
            choices=[
                Choice(
                    "setuptools",
                    name="setuptools - the classic, most widely supported",
                ),
                Choice("hatchling", name="hatchling - modern, fast, PEP 660 native"),
            ],
            default=previous or "setuptools",
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
        ).execute()
    )


def _ask_dependencies(previous: list[str]) -> list[str]:
    deps = list(previous)
    while True:
        if deps:
            console.print(f"  [dim]current dependencies: {', '.join(deps)}[/dim]")
        dep = inquirer.text(
            message="Add a dependency spec (e.g. requests>=2.31) - leave empty to finish:",
            qmark=_QMARK,
            amark=_AMARK,
            style=STYLE,
            validate=lambda v: (not v) or validate_dependency_spec(v)[0],
            invalid_message="Not a valid PEP 508 requirement.",
            filter=_strip,
        ).execute()
        if not dep.strip():
            break
        deps.append(dep.strip())
    return deps


def _ask_tools(previous: list[str]) -> list[str]:
    tool_choices = [
        Choice("include_ruff", name="ruff - fast Python linter and formatter"),
        Choice("include_mypy", name="mypy - static type checking"),
        Choice("include_pytest", name="pytest - unit tests with coverage"),
        Choice("include_pre_commit", name="pre-commit - git hooks"),
    ]
    selected = inquirer.checkbox(
        message="Tooling to set up (space to toggle, enter to confirm):",
        choices=tool_choices,
        default=previous
        or ["include_ruff", "include_mypy", "include_pytest", "include_pre_commit"],
        qmark=_QMARK,
        amark=_AMARK,
        style=STYLE,
    ).execute()
    return [str(item) for item in selected]


def _ask_layout(previous: object = True) -> bool:
    selected = inquirer.select(
        message="Package layout:",
        choices=[
            Choice(
                True,
                name="src layout - recommended (prevents accidental imports of stale copies)",
            ),
            Choice(False, name="flat layout - module at the project root"),
        ],
        default=bool(previous),
        qmark=_QMARK,
        amark=_AMARK,
        style=STYLE,
    ).execute()
    return bool(selected)


def _ask_git_init(previous: object, env: dict) -> bool:
    if not env["git"]:
        console.print("[yellow]  ! git not found on PATH - skipping git initialization.[/yellow]")
        return False
    return _ask_confirm(
        "Initialize a git repository and make the first commit?",
        True if previous is None else previous,
    )


def _ask_gh_repo(previous: object, env: dict) -> bool:
    if not (env["git"] and env["github_cli"]):
        return False
    return _ask_confirm(
        "Create a GitHub repository and push it with gh (interactive auth)?",
        previous,
    )


def _ask_verify_build(previous: object, env: dict) -> bool:
    if not env.get("build_module"):
        console.print(
            "[yellow]  ! 'build' module not found - skipping build verification.[/yellow]"
        )
        return False
    return _ask_confirm(
        "Verify the package builds (python -m build)?",
        previous,
    )


# ---------------------------------------------------------------------------
# Review / edit loop
# ---------------------------------------------------------------------------

_FIELD_LABELS: list[tuple[str, str]] = [
    ("package_name", "Package name"),
    ("version", "Version"),
    ("description", "Description"),
    ("author_name", "Author name"),
    ("author_email", "Author email"),
    ("license_key", "License"),
    ("python_requires", "Python requires"),
    ("build_backend", "Build backend"),
    ("dependencies", "Dependencies"),
    ("tools", "Tooling"),
    ("include_ci", "CI workflow"),
    ("include_publish", "PyPI publish workflow"),
    ("use_src_layout", "Package layout"),
    ("include_cli_entry_point", "CLI entry point"),
    ("include_docs", "Docs scaffold"),
    ("git_init", "Git init"),
    ("create_github_repo", "GitHub repo"),
    ("editable_install", "Editable install"),
    ("verify_build", "Verify build"),
]

_DONE = "__done__"
_ABORT = "__abort__"


def _format_value(value: object) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _show_summary(answers: dict[str, object]) -> None:
    table = Table(title="Your answers", title_style="bold cyan", border_style="cyan")
    table.add_column("Item", style="bold", no_wrap=True)
    table.add_column("Value")
    for key, label in _FIELD_LABELS:
        if key in answers:
            table.add_row(label, _format_value(answers[key]))
    console.print()
    console.print(table)


def _edit_menu(answers: dict[str, object]) -> str:
    choices = [
        Choice(key, name=f"{label}  →  {_format_value(answers[key])}")
        for key, label in _FIELD_LABELS
        if key in answers
    ]
    choices.append(Choice(_DONE, name="Done - scaffold the project"))
    choices.append(Choice(_ABORT, name="Abort"))
    selected = inquirer.select(
        message="Review your answers (edit anything, or finish):",
        choices=choices,
        instruction="↑/↓ to move, Enter to select.",
        qmark=_QMARK,
        amark=_AMARK,
        style=STYLE,
    ).execute()
    return str(selected)


def _ask_field(key: str, answers: dict[str, object], env: dict, identity: dict[str, str]) -> object:
    if key == "package_name":
        return _ask_package_name(str(answers.get("package_name", "")))
    if key == "version":
        return _ask_version(str(answers.get("version", "")))
    if key == "description":
        return _ask_description(
            str(answers.get("description", "")), str(answers.get("package_name", ""))
        )
    if key == "author_name":
        return _ask_author_name(str(answers.get("author_name", "")), identity["name"])
    if key == "author_email":
        return _ask_author_email(str(answers.get("author_email", "")), identity["email"])
    if key == "license_key":
        return _ask_license(str(answers.get("license_key", "")))
    if key == "python_requires":
        return _ask_python_requires(str(answers.get("python_requires", "")))
    if key == "build_backend":
        return _ask_build_backend(str(answers.get("build_backend", "")))
    if key == "dependencies":
        return _ask_dependencies(cast(list, answers.get("dependencies", [])))
    if key == "tools":
        return _ask_tools(cast(list, answers.get("tools", [])))
    if key == "include_ci":
        return _ask_confirm(
            "Add a GitHub Actions CI workflow (lint + test on every push)?",
            answers.get("include_ci", True),
        )
    if key == "include_publish":
        return _ask_confirm(
            "Add a workflow that publishes to PyPI when you push a version tag?",
            answers.get("include_publish", True),
        )
    if key == "use_src_layout":
        return _ask_layout(answers.get("use_src_layout", True))
    if key == "include_cli_entry_point":
        return _ask_confirm(
            "Add a command line entry point (a script on your PATH)?",
            answers.get("include_cli_entry_point", False),
        )
    if key == "include_docs":
        return _ask_confirm(
            "Add mkdocs documentation scaffold?",
            answers.get("include_docs", False),
        )
    if key == "git_init":
        return _ask_git_init(answers.get("git_init", True), env)
    if key == "create_github_repo":
        return _ask_gh_repo(answers.get("create_github_repo", False), env)
    if key == "editable_install":
        return _ask_confirm(
            "Install the new package in editable mode (pip install -e .)?",
            answers.get("editable_install", False),
        )
    if key == "verify_build":
        return _ask_verify_build(answers.get("verify_build", False), env)
    raise KeyError(f"Unknown wizard field: {key}")


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def run_wizard(prefill: dict[str, object] | None = None) -> dict[str, object]:
    """Run the full interactive wizard and return the collected answers.

    Args:
        prefill: Optional values used to skip a question. Currently only
            ``package_name`` is honoured, exactly like ``pypkg --name``.
    """
    prefill = prefill or {}
    env = detect_environment()
    identity = _git_identity()

    answers: dict[str, object] = {}
    skip_name = False
    if prefill.get("package_name"):
        prefilled = str(prefill["package_name"])
        ok, msg = validate_package_name(prefilled)
        if not ok:
            raise ValueError(f"Prefilled package name is invalid: {msg}")
        answers["package_name"] = prefilled
        skip_name = True

    _section("Project")
    answers["package_name"] = _ask_package_name(
        str(answers.get("package_name", "")), skip_prompt=skip_name
    )
    answers["version"] = _ask_version(str(answers.get("version", "")))
    answers["description"] = _ask_description(
        str(answers.get("description", "")), str(answers["package_name"])
    )
    answers["author_name"] = _ask_author_name(str(answers.get("author_name", "")), identity["name"])
    answers["author_email"] = _ask_author_email(
        str(answers.get("author_email", "")), identity["email"]
    )
    answers["license_key"] = _ask_license(str(answers.get("license_key", "")))
    answers["python_requires"] = _ask_python_requires(str(answers.get("python_requires", "")))
    answers["build_backend"] = _ask_build_backend(str(answers.get("build_backend", "")))

    _section("Dependencies")
    answers["dependencies"] = _ask_dependencies(cast(list, answers.get("dependencies", [])))

    _section("Tooling")
    answers["tools"] = _ask_tools(cast(list, answers.get("tools", [])))
    answers["include_ci"] = _ask_confirm(
        "Add a GitHub Actions CI workflow (lint + test on every push)?",
        answers.get("include_ci", True),
    )
    answers["include_publish"] = _ask_confirm(
        "Add a workflow that publishes to PyPI when you push a version tag?",
        answers.get("include_publish", True),
    )

    _section("Features")
    answers["use_src_layout"] = _ask_layout(answers.get("use_src_layout", True))
    answers["include_cli_entry_point"] = _ask_confirm(
        "Add a command line entry point (a script on your PATH)?",
        answers.get("include_cli_entry_point", False),
    )
    answers["include_docs"] = _ask_confirm(
        "Add mkdocs documentation scaffold?",
        answers.get("include_docs", False),
    )

    _section("Finishing touches")
    answers["git_init"] = _ask_git_init(answers.get("git_init", True), env)
    answers["create_github_repo"] = _ask_gh_repo(answers.get("create_github_repo", False), env)
    answers["editable_install"] = _ask_confirm(
        "Install the new package in editable mode (pip install -e .)?",
        answers.get("editable_install", False),
    )
    answers["verify_build"] = _ask_verify_build(answers.get("verify_build", False), env)

    # ---- review / edit loop ---------------------------------------------------
    while True:
        _show_summary(answers)
        action = _edit_menu(answers)
        if action == _DONE:
            break
        if action == _ABORT:
            raise KeyboardInterrupt("Wizard aborted by the user.")
        answers[action] = _ask_field(action, answers, env, identity)

    tools = cast(list, answers.get("tools", []))
    return {
        "package_name": answers["package_name"],
        "version": answers["version"],
        "description": answers["description"],
        "author_name": answers["author_name"],
        "author_email": answers["author_email"],
        "license_key": answers["license_key"],
        "python_requires": answers["python_requires"],
        "build_backend": answers["build_backend"],
        "dependencies": answers["dependencies"],
        "include_ruff": "include_ruff" in tools,
        "include_mypy": "include_mypy" in tools,
        "include_pytest": "include_pytest" in tools,
        "include_pre_commit": "include_pre_commit" in tools,
        "include_ci": answers["include_ci"],
        "include_publish": answers["include_publish"],
        "include_docs": answers["include_docs"],
        "include_cli_entry_point": answers["include_cli_entry_point"],
        "use_src_layout": bool(answers["use_src_layout"]),
        "git_init": answers["git_init"],
        "create_github_repo": answers["create_github_repo"],
        "editable_install": answers["editable_install"],
        "verify_build": answers["verify_build"],
    }


def confirm_answers_noninteractive(spec: object, console_: Console) -> bool:
    """Interactive confirmation used when answers came from a file."""
    from .scaffold import build_context

    ctx = build_context(spec)  # type: ignore[arg-type]
    console_.print()
    console_.rule("[bold]Ready to scaffold[/bold]", style="cyan")
    console_.print(
        f"  package     : [cyan]{ctx['package_name']}[/cyan]"
        f"  ({ctx['build_backend']}, {ctx['python_requires']})"
    )
    console_.print(f"  author      : {ctx['author_name']} <{ctx['author_email']}>")
    console_.print(f"  license     : {ctx['license_key']}")
    if ctx["dependencies"]:
        deps = ", ".join(str(dep) for dep in cast(list, ctx["dependencies"]))
        console_.print(f"  deps        : {deps}")
    console_.rule(style="cyan")
    return inquirer.confirm(
        message="Scaffold this project now?",
        default=True,
        qmark=_QMARK,
        amark=_AMARK,
        style=STYLE,
    ).execute()
