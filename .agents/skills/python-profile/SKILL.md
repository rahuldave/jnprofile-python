---
name: python-profile
description: Use when you run, add or remove the recipes of a Python project that jnterfaces set up, such as just python lint, just test or just install typecheck. It says which tool gives which recipe, and where the files are.
---

# The python profile

The python profile of jnterfaces sets up a Python project with `uv`. A tool
is one unit of the setup, for example `lint`. `just install lint` adds the
packages of the tool to a dependency group in `pyproject.toml`, adds its parts to the config files, and adds its recipes. `just uninstall lint` takes them out.

## The tools and their recipes

| Tool | Packages, in the group | Recipes | Parts in config files | Lines in `.gitignore` and `.worktreedisposable` |
|---|---|---|---|---|
| none, always there | none | `setup`, `version`, `quick`, `clean-cache`, `clean-build`, `clean-deps` | none | `.venv/`, `__pycache__/`, `*.pyc`; also `.local/`, `dist/`, `build/` in `.gitignore` |
| `lint` | ruff, in `lint` | `fmt`, `fmt-check`, `lint` | `ruff.toml` | `.ruff_cache/` |
| `test` | pytest, pytest-cov, in `test` | `test`, `coverage-check`, `cov` | none | `.pytest_cache/`, `.coverage`, `htmlcov/`, `.jnprofile-python/` |
| `parallel-tests` | pytest-xdist, in `test` | none; changes pytest runs | `-n auto --dist=loadfile` in pytest `addopts` | none |
| `integration` | pytest, pytest-cov, in `test` | `integration` | none | as for `test` |
| `docstring` | none; uv runs interrogate | `docstring-check` | none | none |
| `api` | none; uv runs smalldocs | `api-check`, `api-prose-check` | none | `.jnprofile-python/` |
| `typecheck` | ty, in `lint` | `typecheck` | `ty.toml` | none |

The default tools are `lint`, `test`, `docstring` and `api`.

## Parallel tests

The install question `parallel-tests=yes|no` defaults to `no`. Serial runs
avoid worker startup cost and preserve tests that share state. Enabling it
needs jnterfaces 0.7.1 or later. Use
`just install --answer parallel-tests=yes` or `just install parallel-tests`.
This adds pytest-xdist to the `test` dependency group and appends
`-n auto --dist=loadfile` to `[tool.pytest.ini_options].addopts` in
`pyproject.toml`. Existing string or array arguments stay.

Tests in one file run on one worker, so they can share module fixtures and
setup state. Different files can run at the same time. For resources shared
across files, pass `just test --dist=loadgroup` and mark every test that uses
the resource with the same group:

```python
@pytest.mark.xdist_group("fixed-port")
def test_service():
    ...
```

The `xdist_group` mark groups tests only with `--dist=loadgroup`.
`-n auto` uses the physical CPU cores. Set
`PYTEST_XDIST_AUTO_NUM_WORKERS=2` to limit it, or pass `-n 0` to a recipe
to run serially. See the [xdist guide](https://pytest-xdist.readthedocs.io/en/stable/distribution.html).

`just test`, `just integration` and `just quick` read these pytest settings.
The internal `test-paths` command clears `addopts` and stays serial.
pytest-cov merges worker coverage into `coverage.xml`, or `integration.xml`
for integration tests. Before each suite, the profile removes its base
coverage data and all worker shards in `.jnprofile-python/`. It clears `.coverage.*`
for unit tests, `.coverage-integration.*` for integration tests. The other
suite's data stays, so `just coverage-check` can use both reports.

`just install --answer parallel-tests=no` or
`just uninstall parallel-tests` removes only packages and arguments that
the installer added. If `-n` or `--dist` options would remain in
`[tool.pytest.ini_options].addopts` in `pyproject.toml`, remove those options
before disabling the tool.

Run `just install --update` to copy the current profile. With
`parallel-tests=yes`, unchanged arguments added by the installer become
`-n auto --dist=loadfile`. Edited arguments stay unchanged, and deleted
arguments stay absent. A saved `no` answer keeps serial runs.

## Cleanup

The profile needs jnterfaces 0.7.1 or later. After `just install --update`,
the shared `just clean` command calls `just python::clean-cache` along with
workspace cleanup. It previews changes. Add `--apply` to remove eligible
items, or `--json` for one JSON object per decision. Workspace commands handle
branch and worktree cleanup, as the
[shared cleanup guide](https://rahuldave.github.io/jnterfaces/stack-guide.html#workspace-cleanup) describes.
The Python profile handles generated files.

| Command | What it selects | Cost of removal |
|---|---|---|
| `just python::clean-cache` | Recognized `.pyc` files in `__pycache__` whose source is gone; old temporary Git index files in `.jnprofile-python/` | None; usable bytecode stays |
| `just python::clean-build` | Recognized bytecode in project source folders | Python recompiles the modules |
| `just python::clean-build --tools` | Also pytest, Ruff and mypy caches in source folders | Tools rebuild their caches; pytest loses its last-failure state |
| `just python::clean-build --coverage` | Also known coverage data, reports and run records | Rerun tests and coverage checks |
| `just python::clean-build --package` | Also project-root `build/` and `dist/` | Rebuild distributions; keep release copies elsewhere |
| `just python::clean-deps` | The local `.venv`, or local `UV_PROJECT_ENVIRONMENT`, with a recognized `uv.lock` | `uv sync --locked` reinstalls dependencies; unrecorded environment changes are lost |

The build options can be combined. All three commands preview by default
and accept `--apply`, `--json` and `--min-age HOURS`. The default minimum age
is two hours, measured from the newest file or folder modification time in
the selected item. An explicit build or dependency reset still needs
`--apply`. The shared `just clean` calls only `clean-cache`.

Stop tests, builds and package managers before applying cleanup. The command
keeps recent files and skips all removals when a profile step has an
unfinished `.pending` run record. Finish or rerun that step first. It keeps
an active virtual environment too. These checks cannot detect every running
program. The cleanup lock only prevents another cleanup writer for this
profile in this checkout.

Pending records are in `.jnprofile-python/`. The names `run.pending`,
`integration-run.pending` and `prose-run.pending` identify `test`,
`integration` and `api-prose-check`, respectively.

Removal requires a Git project and an ignored item with no tracked files.
Linked paths, paths outside the project, nested Git repositories and
unreadable contents stay. The scan skips environments, installed packages,
project metadata and output folders of other tools. Routine cleanup keeps
reports, usable bytecode and tool caches. Custom output paths and global uv
caches need their own policy. Dependency reset does not run `uv sync` or
save changes made inside an environment; record dependencies with `uv add`
before using it.

## Parts in shared files

A tool adds a part to a file that other profiles and you share, such as
`.gitignore` or `ruff.toml`. `profile.json` lists the lines of a tool under
`lines`, and its other parts under `parts`. `just install` writes the lines
of each tool in a block of their own, at the start of the file.

A config
file gets an include, such as an `extend` or an `extends`, that reads an own
file under `.agents/config/python/`. The key `parts` in `.agents/stack.json`
records each part. `just uninstall` of the tool takes its parts out again,
unless another tool needs them. Your own lines and settings stay, and your
settings win over the settings of the own file.

## How to run a recipe

- **`just python lint`** runs the recipe of the python profile.
- **`just lint`** runs the `lint` of each language of the project. In a
  project that has only Python, it is the same as `just python lint`.
- **`just python::version`** prints the version in `pyproject.toml`, for
  the tag of a release. It prints nothing for no version or a dynamic
  version. It exits with 2 when it cannot read the file, or when the
  version is not in the normal form of PEP 440, such as `v1.2.3`.
- **`just python::quick [ARGS...]`** runs `fmt-check`, `lint`, `typecheck`
  and the unit tests with a plain pytest, each only when its tool is
  installed. It measures no coverage and writes no report. Extra arguments
  go to pytest. Use it in a fix round, and run `just check` once on the
  final tree. `just quick` runs it in each language that has it.
- **`just verify`** runs every installed check of each language, then `git
  diff --check`. For Python, the checks are `fmt-check`, `lint`, `integration`,
  `test`, `coverage-check`, `docstring-check`, `api-check` and
  `typecheck`, for each tool that is installed.
- **With more than one language**, a combined recipe such as `just test x`
  gives the same arguments to each language. To give arguments to one
  language, run `just python test x`.

A project that jnterfaces started has the combined recipes, such as `just
lint` and `just verify`. If its Justfile has its own recipe with the
same name, that recipe runs. A project with a Justfile of its own gets the
module only, so it runs `just python NAME`.

## Where the files are

- **`.agents/just/python/`** holds the recipe files. The installer writes
  them. Do not edit them, because the next `just install` names an edited
  file and does not update it. Put your own recipes in the Justfile.
- **`.agents/config/python/`** holds the own files, such as `ruff.toml`. The
  installer writes them. Do not edit them. Put a setting of yours in
  `ruff.toml`, where it wins.

## The steps of `just check`

- **`fmt-check`** fails when ruff would change the format of a file. It
  changes no file. Run `just fmt` to fix it.
- **`coverage-check`** fails on each changed line of code that no test runs.
  On the first commit, it fails on each line of code that no test runs.
  - A line with `# pragma: no cover` counts as run. The `test-review` target
    judges each new pragma.
  - A changed file that no test imports fails.
  - It reads the report that `test` wrote in the same run of `just check`.
    Otherwise it runs the tests first.
  - With the `integration` tool, and with `integration` in the key `steps`
    of `.agents/stack.json`, a line that only the integration tests run
    counts as run. Then it also runs `just integration` when that report is
    not from the same run.
  - The test files, `.agents`, `.claude` and `.codex` do not count. Nor do
    the files that `.agents/generated.txt` or `.agents/coverage-exclude.txt`
    of the parent commit names. The config of coverage.py comes from the
    commit itself, so `test-review` judges each change to it.
- **`docstring-check`** fails on each module, class, function or method with
  no docstring, public or private. It names the file and the line. A magic
  method, such as `__repr__`, `__init__`, an `@overload` stub, a property
  setter and a property deleter do not count. The files that
  `.agents/generated.txt` of the parent commit names do not count.
- **`integration`** runs the tests in `tests/integration`, before
  `coverage-check`. Then `just test` does not run them. Put a test there
  when it needs a real service or a slow setup.
- **`api-check`** fails on each function, method or class with no
  docstring, no type, or no docment, the comment after a parameter or after
  the return type. smalldocs checks private functions too. The step
  `docs-check` of the docs role runs it. Without that role, no step runs it,
  but `just api-check` still works. Its output names the module and the
  function, as `m:sub(a): no docment`. Write the docment as a comment:

  ```python
  def add(
      a: int,  # The first number
      b: int,  # The second number
  ) -> int:  # The sum
      """Add A and B."""
  ```

- **`api-prose-check`** checks the API page of each changed module with the
  checker of nossaifd. Fix a hard problem in the docstring that it comes
  from. `api-check` runs it, and it runs once in a run of `just check`. In
  CI, or with `--base REF`, it checks the modules changed since the base
  that `prose-check` of nossaifd takes.

## Rules for agents

- Run the recipes, not the tools. Write `just test`, not `uv run pytest`.
- To add a tool, run `just install NAME`. Do not run `uv add` for the
  packages of a tool, because then the installer does not own them.
- A recipe of a tool that is not installed does not exist. If `just python
  typecheck` is missing, run `just install typecheck`.
