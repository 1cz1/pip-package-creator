"""Command line interface for pip-package-creator.

* ``pypkg``                      — launch the interactive TUI wizard
* ``pypkg --answers file.json``  — scaffold non-interactively from answers
* ``pypkg --name my-pkg``        — same as ``pypkg`` but with the name pre-filled
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.tree import Tree

from . import __version__
from .checks import check_pypi_availability
from .poststeps import create_github_repo, editable_install, init_git, verify_build
from .scaffold import ProjectSpec, scaffold_project, spec_from_answers
from .validators import LICENSES
from .wizard import confirm_answers_noninteractive, run_wizard

app = typer.Typer(
    add_completion=False,
    invoke_without_command=True,
    no_args_is_help=False,
    help="Scaffold a production-ready PyPI package from an interactive wizard.",
)

console = Console()

_BANNER = (
    "[bold cyan]pip-package-creator[/bold cyan] [dim]v{version}[/dim]\n"
    "[dim]Answer a few questions and get a complete, publishable Python package.[/dim]"
)


def _setup_utf8() -> None:
    """Force UTF-8 on the std streams so rich output never crashes.

    Windows consoles default to an ANSI code page (e.g. cp1252) which cannot
    encode box-drawing characters used by rich. This is a no-op on modern
    Python on macOS/Linux and on Windows terminals that already use UTF-8.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def _interactive() -> bool:
    """True when we can safely ask the user questions (real terminal)."""
    return bool(sys.stdin.isatty() and sys.stdout.isatty())


def _print_banner() -> None:
    console.print(Panel(_BANNER.format(version=__version__), border_style="cyan", expand=False))
    console.print()


def _print_file_tree(project_name: str, files: list[Path]) -> None:
    tree = Tree(f"[bold cyan]{project_name}/[/bold cyan]")

    def add_dict(node: Tree, items: dict[str, object]) -> None:
        for key, value in items.items():
            if value is None:
                node.add(key)
            else:
                child = node.add(f"[bold]{key}/[/bold]")
                add_dict(child, value)  # type: ignore[arg-type]

    structure: dict[str, object] = {}
    for rel in sorted(files, key=lambda p: (len(p.parts), str(p))):
        cursor = structure
        for part in rel.parts[:-1]:
            existing = cursor.get(part)
            if existing is None:
                existing = {}
                cursor[part] = existing
            cursor = existing  # type: ignore[assignment]
        cursor[rel.parts[-1]] = None

    add_dict(tree, structure)
    console.print(tree)


def _show_next_steps(spec: ProjectSpec, project_dir: Path, created: list[Path]) -> None:
    console.print()
    console.print(Rule(style="cyan"))
    console.print("[bold cyan]Next steps[/bold cyan]")
    console.print("  [dim]# your package lives here[/dim]")
    console.print(f"  cd {spec.package_name}")
    console.print("  [dim]# run the tests locally[/dim]")
    console.print("  pytest")
    if spec.include_ruff:
        console.print("  ruff check .")
    if spec.include_mypy:
        console.print(f"  mypy {spec.module_name}")
    console.print("  [dim]# when ready, publish your first release:[/dim]")
    console.print(f"  git tag v{spec.version} && git push origin v{spec.version}")
    if spec.verify_build:
        console.print(
            f"  [dim]# a built wheel + sdist should now exist in[/dim] {spec.package_name}/dist"
        )


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    # Typer resolves these annotations at runtime via get_type_hints(), so we
    # keep Optional[...] (instead of `X | None`) for Python 3.9 compatibility.
    answers: Optional[Path] = typer.Option(  # noqa: UP045
        None,
        "--answers",
        "-a",
        help="JSON file with answers (skips the interactive wizard).",
        exists=True,
        file_okay=True,
        dir_okay=False,
        readable=True,
    ),
    name: Optional[str] = typer.Option(  # noqa: UP045
        None, "--name", "-n", help="Package name; pre-fills the wizard."
    ),
    output_dir: str = typer.Option(
        ".",
        "--output-dir",
        "-o",
        help="Directory to create the project in (default: current directory).",
    ),
    skip_pypi_check: bool = typer.Option(
        False,
        "--skip-pypi-check",
        help="Skip the live PyPI availability check for the package name.",
    ),
    show_version: bool = typer.Option(False, "--version", help="Show the tool version and exit."),
    list_licenses: bool = typer.Option(
        False, "--list-licenses", help="List supported licenses and exit."
    ),
) -> None:
    """Scaffold a production-ready PyPI package."""
    _setup_utf8()

    if show_version:
        console.print(f"pip-package-creator {__version__}")
        raise typer.Exit()

    if list_licenses:
        console.print("Supported licenses:")
        for key, info in LICENSES.items():
            console.print(f"  {key:<12} {info.name}")
        raise typer.Exit()

    try:
        spec = _collect_spec(answers, name, skip_pypi_check)
    except KeyboardInterrupt:
        console.print("[yellow]Aborted.[/yellow]")
        raise typer.Exit(1) from None
    except json.JSONDecodeError as exc:
        console.print(
            Panel(
                f"[red]Invalid JSON in answers file: {exc}[/red]",
                title="Cannot continue",
                border_style="red",
            )
        )
        raise typer.Exit(1) from exc
    except ValueError as exc:
        console.print(Panel(f"[red]{exc}[/red]", title="Cannot continue", border_style="red"))
        raise typer.Exit(1) from exc

    _print_banner()

    if answers is not None:
        problems = spec.validate()
        if problems:
            console.print(
                Panel(
                    "[red]" + "\n".join(f"  - {p}" for p in problems) + "[/red]",
                    title="Incomplete answers",
                    border_style="red",
                )
            )
            console.print(
                "[yellow]Provide the missing keys in your answers file and try again.[/yellow]"
            )
            raise typer.Exit(1)
        if not skip_pypi_check:
            available, error = check_pypi_availability(spec.package_name)
            if available is False:
                console.print(
                    f"[yellow]Note: '{spec.package_name}' already exists on PyPI.[/yellow]"
                )
        if _interactive():
            if not confirm_answers_noninteractive(spec, console):
                console.print("[yellow]Aborted.[/yellow]")
                raise typer.Exit(0)

    try:
        project_dir, created = scaffold_project(spec, output_dir)
    except FileExistsError as exc:
        if _interactive():
            from InquirerPy import inquirer

            if inquirer.confirm(
                message=f"{exc} already exists and is not empty. Overwrite its contents?",
                default=False,
            ).execute():
                project_dir, created = scaffold_project(spec, output_dir, overwrite=True)
            else:
                console.print(
                    "[yellow]Aborted - choose a different package name or --output-dir.[/yellow]"
                )
                raise typer.Exit(1) from exc
        else:
            console.print(
                f"[red]{exc} already exists. Use --output-dir to pick another location.[/red]"
            )
            raise typer.Exit(1) from exc

    console.print(
        Panel(
            f"Scaffolded [bold cyan]{spec.package_name}[/bold cyan] "
            f"({len(created)} files) into [bold]{project_dir}[/bold]",
            border_style="green",
            title="Done",
        )
    )
    _print_file_tree(spec.package_name, created)

    _run_post_steps(spec, project_dir)
    _show_next_steps(spec, project_dir, created)


def _collect_spec(answers: Path | None, name: str | None, skip_pypi_check: bool) -> ProjectSpec:
    """Build the :class:`ProjectSpec` from answers, a name, or the wizard."""
    if answers is not None:
        data = json.loads(answers.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("The answers file must contain a JSON object.")
        return spec_from_answers(data)

    prefill: dict[str, object] = {"package_name": name} if name else {}
    collected = run_wizard(prefill=prefill)
    return spec_from_answers(collected)


def _run_post_steps(spec: ProjectSpec, project_dir: Path) -> None:
    """Run the optional finish steps the user asked for."""
    if spec.git_init:
        console.print()
        console.print(Rule(style="cyan"))
        console.print("[bold]Finishing touches[/bold]")
        init_git(project_dir, console)
        if spec.create_github_repo:
            create_github_repo(project_dir, spec.package_name, console)
    if spec.editable_install:
        console.print()
        editable_install(project_dir, console)
    if spec.verify_build:
        console.print()
        verify_build(project_dir, console)
