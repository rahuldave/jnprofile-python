"""Preview Python cache, build and dependency cleanup; remove only with --apply."""

import argparse
import importlib.util
import os
from pathlib import Path
import re
import sys
import tomllib

from cleanup_support import hours, item, run, walk


WORK = ".jnprofile-python"
INDEX = re.compile(r"tmp[a-z0-9_]{8}\.index(?:\.lock)?$")


def bytecode(path):
    """Recognize a modern bytecode header without importing or executing project code."""
    if path.is_symlink():
        return False
    try:
        with path.open("rb") as handle:
            header = handle.read(16)
        return len(header) == 16 and header[2:4] == b"\r\n" and int.from_bytes(header[4:8], "little") in (0, 1, 3)
    except OSError:
        return False


def orphan(path):
    """Keep unknown bytecode and caches whose source still exists, including linked source."""
    if not bytecode(path):
        return "unknown bytecode header"
    try:
        source = Path(importlib.util.source_from_cache(str(path)))
    except ValueError:
        return "unknown cache filename"
    return None if not os.path.lexists(source) else "source exists; keep its usable bytecode"


def dependencies(root):
    """Select the local uv environment only when a lock file can recreate its dependencies."""
    target = Path(os.environ.get("UV_PROJECT_ENVIRONMENT", ".venv"))
    target = target if target.is_absolute() else root / target
    active = os.environ.get("VIRTUAL_ENV")
    keep = None
    try:
        data = tomllib.loads((root / "uv.lock").read_text())
        packages = data.get("package")
        if (
            type(data.get("version")) is not int
            or data["version"] != 1
            or not isinstance(packages, list)
            or not packages
            or not all(
                isinstance(package, dict)
                and isinstance(package.get("name"), str)
                and isinstance(package.get("version"), str)
                and isinstance(package.get("source"), dict)
                for package in packages
            )
        ):
            keep = "uv.lock is not a recognized dependency lock"
        elif not (target / "pyvenv.cfg").is_file():
            keep = "directory is not a recognized virtual environment"
    except (OSError, ValueError):
        keep = "a readable uv.lock is required for an environment reset"
    if active and Path(active).resolve() == target.resolve():
        keep = "this virtual environment is active"
    if Path(sys.prefix).resolve() == target.resolve():
        keep = "the cleanup interpreter is running in this environment"
    return item(
        target,
        "explicit reset of the project dependency environment",
        "uv sync --locked reinstalls dependencies; unrecorded environment changes are discarded",
        keep,
    )


def candidates(root, args):
    """Keep routine cleanup small; packaging, tool caches and reports need explicit selection."""
    if args.part == "deps":
        yield dependencies(root)
        return
    for folder, dirs, files in walk(root):
        if folder.name == "__pycache__":
            for name in files:
                if name.endswith(".pyc"):
                    path = folder / name
                    keep = (
                        orphan(path) if args.part == "cache" else None if bytecode(path) else "unknown bytecode header"
                    )
                    yield item(
                        path,
                        "orphan bytecode" if args.part == "cache" else "explicit bytecode cleanup",
                        "none; source is absent" if args.part == "cache" else "Python recompiles the module",
                        keep,
                        check=(lambda path=path: orphan(path)) if args.part == "cache" else None,
                    )
        if args.part == "build" and args.tools:
            for name in list(dirs):
                if name in {".pytest_cache", ".ruff_cache", ".mypy_cache"}:
                    yield item(
                        folder / name,
                        "explicit diagnostic cache reset",
                        "tools rebuild their caches; pytest last-failure state is lost",
                    )
                    dirs.remove(name)
    if args.part == "cache":
        work = root / WORK
        if work.is_dir() and not work.is_symlink():
            for path in sorted(work.iterdir()):
                if INDEX.fullmatch(path.name):
                    yield item(
                        path,
                        "old scratch index left by a profile step",
                        "none",
                        None if bytecode_index(path) else "unknown scratch index header",
                    )
    if args.part == "build":
        if args.coverage:
            for name in (
                ".coverage",
                "htmlcov",
                f"{WORK}/.coverage",
                f"{WORK}/.coverage-integration",
                f"{WORK}/coverage.xml",
                f"{WORK}/integration.xml",
                f"{WORK}/kept.xml",
                f"{WORK}/run.json",
                f"{WORK}/integration-run.json",
            ):
                yield item(root / name, "explicit coverage report reset", "rerun tests and coverage checks")
        if args.package:
            for name in ("build", "dist"):
                yield item(
                    root / name,
                    "explicit packaging output reset",
                    "rebuild distributions; retained copies must be stored elsewhere",
                )


def bytecode_index(path):
    """Recognize a Git index generated by the profile's temporary-index operation."""
    if path.is_symlink() or not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            return handle.read(4) == b"DIRC"
    except OSError:
        return False


def main(argv=None):
    """Implement the profile cleanup contract, without running a package manager."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="part", required=True)
    for name in ("cache", "build", "deps"):
        part = commands.add_parser(name)
        part.add_argument("--apply", action="store_true")
        part.add_argument("--json", action="store_true")
        part.add_argument("--min-age", type=hours, default=2.0, metavar="HOURS")
        if name == "build":
            part.add_argument("--tools", action="store_true", help="reset pytest, Ruff and mypy caches")
            part.add_argument("--coverage", action="store_true", help="reset coverage reports and inputs")
            part.add_argument("--package", action="store_true", help="reset project-root build and dist directories")
    return run(parser.parse_args(argv), "python", candidates)


if __name__ == "__main__":
    raise SystemExit(main())
