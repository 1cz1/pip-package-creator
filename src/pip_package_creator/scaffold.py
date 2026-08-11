"""The scaffold engine: turns a :class:`ProjectSpec` into a real project.

Rendering happens fully in memory first; files are written only after every
template has rendered successfully, and the target directory is removed again if
anything fails midway. This keeps the filesystem in a clean state on error.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .validators import (
    LICENSES,
    normalize_module_name,
    parse_python_requires,
    python_requires_classifiers,
    suggest_keywords,
)

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

# ---------------------------------------------------------------------------
# The collected answers
# ---------------------------------------------------------------------------


@dataclass
class ProjectSpec:
    package_name: str = ""
    module_name: str = ""
    version: str = "0.1.0"
    description: str = ""
    author_name: str = ""
    author_email: str = ""
    license_key: str = "MIT"
    python_requires: str = ">=3.9"
    build_backend: str = "setuptools"
    dependencies: list[str] = field(default_factory=list)
    include_ruff: bool = True
    include_mypy: bool = True
    include_pytest: bool = True
    include_pre_commit: bool = True
    include_ci: bool = True
    include_publish: bool = True
    include_docs: bool = False
    include_cli_entry_point: bool = False
    use_src_layout: bool = True
    git_init: bool = True
    create_github_repo: bool = False
    editable_install: bool = False
    verify_build: bool = False
    homepage: str = ""
    repository: str = ""
    copyright_holder: str = ""
    year: str = str(_dt.date.today().year)

    def __post_init__(self) -> None:
        self.package_name = self.package_name.strip()
        if not self.module_name:
            self.module_name = normalize_module_name(self.package_name)
        if not self.description:
            self.description = f"A Python package named {self.package_name}."
        if not self.copyright_holder:
            self.copyright_holder = self.author_name or self.package_name

    def validate(self) -> list[str]:
        """Return a list of problems; empty list means the spec is complete."""
        problems: list[str] = []
        if not self.package_name:
            problems.append("package_name is required")
        if not self.author_name:
            problems.append("author_name is required")
        if not self.author_email:
            problems.append("author_email is required")
        if self.license_key not in LICENSES:
            problems.append(f"unsupported license: {self.license_key!r}")
        if self.build_backend not in ("setuptools", "hatchling"):
            problems.append(f"unsupported build backend: {self.build_backend!r}")
        return problems


_KNOWN_KEYS = {f for f in ProjectSpec.__dataclass_fields__}  # type: ignore[attr-defined]


def spec_from_answers(answers: dict[str, object]) -> ProjectSpec:
    """Build a :class:`ProjectSpec` from a (partial) answers dict.

    Unknown keys are ignored so that older/newer ``answers.json`` files keep
    working. Missing keys fall back to the wizard defaults.
    """
    filtered = {k: v for k, v in answers.items() if k in _KNOWN_KEYS}
    return ProjectSpec(**filtered)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Context for the templates
# ---------------------------------------------------------------------------


def _ci_python_versions(min_version: str) -> list[str]:
    """Pick the Python versions for the CI matrix from the minimum supported."""
    major, minor = (int(p) for p in min_version.split("."))
    if major != 3:
        return [min_version]
    versions = [f"3.{m}" for m in range(minor, 14)]
    if len(versions) > 4:
        versions = versions[:2] + ["3.13"]
    return versions or [min_version]


def _mypy_target(python_min: str) -> str:
    """Modern mypy no longer supports target versions below 3.10."""
    major, minor = (int(p) for p in python_min.split("."))
    if (major, minor) < (3, 10):
        return "3.10"
    return python_min


def build_context(spec: ProjectSpec) -> dict[str, object]:
    """Compute the full variable set handed to every Jinja2 template."""
    license_info = LICENSES[spec.license_key]
    python_min = parse_python_requires(spec.python_requires)["min"]
    assert python_min is not None

    dev_deps: list[str] = []
    if spec.include_pytest:
        dev_deps += ["pytest>=8.0", "pytest-cov>=5.0"]
    if spec.include_ruff:
        dev_deps.append("ruff>=0.4")
    if spec.include_mypy:
        dev_deps.append("mypy>=1.8")
    if spec.include_pre_commit:
        dev_deps.append("pre-commit>=3.5")

    urls: dict[str, str] = {}
    if spec.repository:
        urls["Repository"] = spec.repository
    if spec.homepage:
        urls["Homepage"] = spec.homepage

    package_dir = f"src/{spec.module_name}" if spec.use_src_layout else spec.module_name

    return {
        "package_name": spec.package_name,
        "module_name": spec.module_name,
        "version": spec.version,
        "description": spec.description,
        "author_name": spec.author_name,
        "author_email": spec.author_email,
        "license_key": spec.license_key,
        "license_name": license_info.name,
        "license_classifier": license_info.classifier,
        "python_requires": spec.python_requires,
        "python_min": python_min,
        "python_min_compact": python_min.replace(".", ""),
        "python_min_mypy": _mypy_target(python_min),
        "python_version_classifiers": python_requires_classifiers(spec.python_requires),
        "ci_python_versions": _ci_python_versions(python_min),
        "build_backend": spec.build_backend,
        "dependencies": spec.dependencies,
        "dev_dependencies": dev_deps,
        "use_src_layout": spec.use_src_layout,
        "package_dir": package_dir,
        "include_ruff": spec.include_ruff,
        "include_mypy": spec.include_mypy,
        "include_pytest": spec.include_pytest,
        "include_pre_commit": spec.include_pre_commit,
        "include_ci": spec.include_ci,
        "include_publish": spec.include_publish,
        "include_docs": spec.include_docs,
        "include_cli_entry_point": spec.include_cli_entry_point,
        "keywords": suggest_keywords(spec.package_name),
        "urls": urls,
        "repository_url": spec.repository,
        "copyright_holder": spec.copyright_holder,
        "year": spec.year,
    }


# ---------------------------------------------------------------------------
# File manifest
# ---------------------------------------------------------------------------

Condition = Callable[[ProjectSpec], bool]
TemplateRef = object  # str or Callable[[ProjectSpec], str]


def _package_root(spec: ProjectSpec) -> str:
    return f"src/{spec.module_name}" if spec.use_src_layout else spec.module_name


def _file_manifest() -> list[tuple[str, str | Callable[[ProjectSpec], str], Condition | None]]:
    """Return ``(target_path, template_name, condition)`` tuples.

    ``condition`` controls whether the file is included for a given spec.
    ``None`` means always include. Target paths are relative to the project
    root that gets created; the literal token ``{pkg}`` marks the location of
    the importable package directory and is resolved per spec at render time.
    """

    def want(flag: str) -> Condition:
        return lambda spec: bool(getattr(spec, flag))

    def backend_template(spec: ProjectSpec) -> str:
        return f"pyproject.{spec.build_backend}.j2"

    manifest: list[tuple[str, str | Callable[[ProjectSpec], str], Condition | None]] = [
        ("pyproject.toml", backend_template, None),
        ("README.md", "README.j2", None),
        ("LICENSE", "license", None),
        (".gitignore", "gitignore.j2", None),
        ("CHANGELOG.md", "CHANGELOG.j2", None),
        (".pre-commit-config.yaml", "pre_commit.j2", want("include_pre_commit")),
        (".github/workflows/ci.yml", "workflow_ci.j2", want("include_ci")),
        (".github/workflows/publish.yml", "workflow_publish.j2", want("include_publish")),
        ("docs/mkdocs.yml", "mkdocs.j2", want("include_docs")),
        ("docs/index.md", "docs_index.j2", want("include_docs")),
        ("tests/test_core.py", "test_core.j2", want("include_pytest")),
        ("{pkg}/__init__.py", "package__init__.j2", None),
        ("{pkg}/_version.py", "package_version.j2", None),
        ("{pkg}/py.typed", "package_pytyped", None),
        ("{pkg}/core.py", "package_core.j2", None),
        ("{pkg}/cli.py", "package_cli.j2", want("include_cli_entry_point")),
    ]

    return manifest


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _license_content(spec: ProjectSpec) -> str:
    text = LICENSES[spec.license_key].text()
    return text.replace("{year}", spec.year).replace("{copyright_holder}", spec.copyright_holder)


def render_project_files(spec: ProjectSpec) -> list[tuple[Path, str]]:
    """Render every file for ``spec`` in memory.

    Returns ``(relative_path, content)`` pairs. Raises ``ValueError`` if the
    spec is incomplete and :class:`TemplateError` if a template is broken.
    """
    problems = spec.validate()
    if problems:
        raise ValueError("; ".join(problems))

    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        keep_trailing_newline=True,
        undefined=StrictUndefined,
    )

    rendered: list[tuple[Path, str]] = []
    for target, template, condition in _file_manifest():
        if condition is not None and not condition(spec):
            continue
        if callable(template):
            template = template(spec)
        if template == "license":
            content = _license_content(spec)
        else:
            content = env.get_template(template).render(**build_context(spec))
        rendered.append((Path(target.replace("{pkg}", _package_root(spec))), content))
    return rendered


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def scaffold_project(
    spec: ProjectSpec,
    output_dir: str | Path = ".",
    overwrite: bool = False,
) -> tuple[Path, list[Path]]:
    """Create the project on disk inside ``output_dir/<package_name>``.

    Returns ``(project_dir, created_files)``. Raises ``FileExistsError`` if the
    target directory already exists and is not empty (unless ``overwrite``).
    Any failure while writing cleans up the partially created directory.
    """
    problems = spec.validate()
    if problems:
        raise ValueError("; ".join(problems))

    output = Path(output_dir).expanduser().resolve()
    project_dir = output / spec.package_name

    if project_dir.exists():
        if not overwrite:
            raise FileExistsError(str(project_dir))
        _remove_tree(project_dir)

    project_dir.mkdir(parents=True)

    created: list[Path] = []
    try:
        for rel_path, content in render_project_files(spec):
            dest = project_dir / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            created.append(rel_path)
    except Exception:
        _remove_tree(project_dir)
        raise

    return project_dir, created


def _remove_tree(path: Path) -> None:
    """Recursively delete a directory tree, best-effort."""
    import shutil

    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
