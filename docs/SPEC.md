# worktree-py Specification

## Goal

Build a Python `wt` CLI for Git worktree management using a bare repository layout:

```text
project/
  .bare/        # real Git repository
  .git          # file containing: gitdir: ./.bare
  main/         # worktree for canonical branch
  feature/auth/ # worktree for branch feature/auth in nested path mode
```

The tool should preserve the compact workflow and shorthand command names while fitting a Python/xonsh-oriented dotfiles environment.

## Implementation Direction

- Python 3.12+ package named `worktree-py`.
- Console script name: `wt`.
- CLI framework: Typer.
- Interactive UI: Rich plus prompt-toolkit or a prompt-toolkit-based library.
- Git backend: system `git` via `subprocess.run` with argv lists, not shell string construction.
- Config format: TOML by default, with room for migration/import helpers later.
- Target platforms: macOS and Linux first.
- License: MIT for the tool.

## Command Surface

| Command                                                                | Alias  | Purpose                                                             |
| ---------------------------------------------------------------------- | ------ | ------------------------------------------------------------------- |
| `wt clone <url> [--remote name]... [--own]`                            | `wt c` | Clone a remote repository into the bare worktree layout.            |
| `wt new <name> [--remote name]...`                                     | `wt n` | Create a new project with an empty bare repo and initial worktree.  |
| `wt add <branch> [-b [<start-point>]]`                                 | `wt a` | Add an existing branch worktree, or create a branch and worktree.   |
| `wt remove [<branch>] [-b] [-f] [--discard]`                           | `wt r` | Remove a worktree, optionally deleting the branch.                  |
| `wt list`                                                              | `wt l` | List worktrees with branch, commit, path, and clean/dirty status.   |
| `wt fetch`                                                             | `wt f` | Fetch/prune configured remotes, tolerating partial remote failures. |
| `wt init [--dry-run] [-y] [--plan] [--apply] [--apply-plan id]`        | none   | Convert a normal clone into the bare worktree layout.               |
| `wt deinit [branch] [--dry-run] [-y] [--stash-dirty] [--remove-extra]` | none   | Convert a bare layout back to a normal checkout.                    |
| `wt abort`                                                             | none   | Abort and restore the latest incomplete wt operation.               |
| `wt doctor`                                                            | none   | Validate layout, worktree registrations, and state metadata.        |
| `wt stash <subcommand>`                                                | none   | Manage named wt stashes with SQLite metadata and Git object refs.   |
| `wt config <subcommand>`                                               | none   | Inspect and edit layered TOML configuration.                        |

Aliases are first-class and should be documented in help output.

## Repository Layout Rules

- The project root contains `.bare/` and a `.git` file pointing to `.bare/`.
- Worktrees are sibling directories under the project root.
- Commands may run from the project root or any managed worktree unless explicitly restricted.
- Project root detection walks upward looking for either `.bare/HEAD` or a `.git` file that points to `.bare`.
- Worktree operations use `GIT_DIR=<project>/.bare git ...` semantics, implemented through subprocess environment overrides.

## Path Styles

Supported path styles:

- `nested`: branch `feature/auth` maps to `project/feature/auth`.
- `flat`: branch `feature/auth` maps to `project/feature_auth` by default.

Config keys:

```toml
branch_path_style = "nested" # or "flat"
flat_separator = "_"
```

## Config

Global config path:

```text
~/.config/worktree-py/config.toml
```

Config is layered in this order:

1. Built-in defaults.
2. Global XDG config: `~/.config/worktree-py/config.toml`.
3. Tracked project config: `<project-root>/.wt.toml`.
4. Local untracked project config: `<project-root>/.wt/config.toml`.
5. CLI flags.

Later layers override earlier layers. TOML remains the editable config format; SQLite stores observed state and history.

Proposed global config:

```toml
branch_path_style = "nested"
flat_separator = "_"
default_remotes = "prompt"

[remotes]
github = "git@github.com:myuser/${project}.git"
gitlab = "git@gitlab.com:myuser/${project}.git"
```

Project config path:

```text
<project-root>/.wt.toml
```

Project state path:

```text
<project-root>/.wt/repo.db
```

Project template path:

```text
<project-root>/.wt/templates/
```

Files under `.wt/templates/` are copied into newly added worktrees after `git worktree add` completes. Existing files
in the target worktree are not overwritten.

Large-file CAS path:

```text
<project-root>/.wt/objects/sha256/<first-two-hex>/<sha256>
```

When wt state is moved into a normal checkout, CAS objects move with the state directory:

```text
<repo>/.git/worktree-py/objects/sha256/<first-two-hex>/<sha256>
```

The state database is SQLite and stores metadata only. Git remains the source of truth for repository objects,
refs, branches, and worktrees.

Proposed project config:

```toml
[hooks]
copy = [".env.example", "Makefile.local"]
symlink = [".env", "node_modules"]
run = ["make setup", "npm install"]
```

## Command Behavior

### `wt c` / `wt clone`

- Derive project name from URL by removing query/fragment, trailing slash, and `.git` suffix.
- Create `<cwd>/<project>/.bare` with `git clone --bare`.
- Write `<project>/.git` containing `gitdir: ./.bare`.
- Detect the canonical/default branch from the cloned bare repo HEAD; fallback to `main`.
- Configure remotes from config and `--remote` flags.
- Default contributing flow: rename `origin` to `upstream`, then add selected user remotes.
- `--own` flow: selected first remote becomes canonical `origin` equivalent; additional selected remotes are added.
- Fetch all remotes after remote configuration.
- Create the initial worktree for the default branch.

### `wt n` / `wt new`

- Create `<cwd>/<name>/.bare` with `git init --bare`.
- Write `.git` pointer file.
- Add configured selected remotes.
- Determine default branch from `git config --get init.defaultBranch`, fallback `main`.
- Create an orphan initial worktree for the default branch.

### `wt a` / `wt add`

- Usage: `wt a <branch> [-b [<start-point>]]`.
- Without `-b`, branch must exist locally or on exactly one remote.
- If the branch already has a registered worktree and the path still exists, print the path and exit success.
- If a stale registered worktree is detected, fail with a prune hint.
- If target path conflicts with another worktree/directory, fail.
- With `-b`, create the branch and worktree.
- If `-b` has no start point and command runs from an existing worktree, use that worktree's branch as the start point.
- If hooks are configured, run them only when adding from inside an existing source worktree.
- Print the worktree path to stdout for xonsh helpers to consume.

### `wt r` / `wt remove`

- Usage: `wt r [<branch>] [-b] [-f]`.
- If branch is omitted, show a numbered Rich table of managed worktrees and prompt for a selection.
- Refuse to remove a worktree while the current directory is inside it.
- Dirty worktrees prompt interactively by default: save as a wt stash, discard, or cancel.
- `-f` / `--force` skips the prompt, saves dirty changes as a wt stash automatically, then removes the worktree.
- `--discard` / `--no-save` is the explicit destructive path and removes dirty changes without saving.
- Remove the worktree with `git worktree remove`.
- Clean empty parent directories created by nested path style.
- If `-b` is given, delete the branch after worktree removal unless it is the bare repo HEAD or checked out elsewhere.

### `wt l` / `wt list`

- Parse `git worktree list --porcelain`.
- Exclude the bare repo entry.
- Show relative path, branch, short HEAD, and clean/dirty status.
- Use Rich table output.

### `wt f` / `wt fetch`

- Fetch each configured remote with `--prune`.
- Print successful fetch output.
- Warn for failed remotes.
- Exit system-error only if every remote fails.

### `wt init`

- Convert a normal clone into the `.bare` layout.
- `--dry-run` prints planned actions without modifying files.
- `--plan` persists a topology plan in the global transaction DB and prints its id without modifying files.
- `--apply` applies the latest planned topology operation for the current repo after validating it.
- `--apply-plan <id>` applies a persisted topology plan after validating the current repo still matches it.
- `wt abort` restores an incomplete conversion from `.wt-init.json` and `.wt-init-preserve`.
- Refuse if not a git repo, already inside a worktree, or the repo already has Git worktrees.
- Refuse tracked uncommitted changes.
- Refuse active Git operation states such as merge, rebase, cherry-pick, revert, or bisect.
- Refuse sparse checkouts until that workflow has explicit support.
- Refuse submodules and nested Git repositories until preservation semantics are intentionally implemented.
- Refuse existing `.bare`, `.wt`, `.wt-init-preserve`, or target worktree path conflicts.
- Write `.wt-init.json` before moving files so interrupted conversions can be detected and aborted.
- Preserve untracked and ignored files by copying them into the new initial worktree before root cleanup.
- Move `.git/` to `.bare/`, write `.git` pointer file, move bare HEAD to a placeholder, and create the initial worktree.
- Remove orphaned root files only after successful worktree creation and preservation.
- This command is high risk and should have the strongest test coverage.

### `wt deinit`

- Convert a bare `wt` project back to a normal Git checkout with a `.git/` directory.
- May be run from the wt project root or from inside a managed worktree.
- If run from inside a managed worktree without an explicit branch argument, that worktree branch is selected as
  the checkout to promote into the normal repo root.
- `--plan` persists a topology plan in the global transaction DB and prints its id without modifying files.
- `--apply` applies the latest planned topology operation for the current repo after validating it.
- `--apply-plan <id>` applies a persisted topology plan after validating the current repo still matches it.
- Refuse if more than one linked worktree exists unless `--remove-extra` is passed.
- Refuse dirty worktrees unless `--stash-dirty` is passed.
- `--stash-dirty` saves dirty selected and extra worktrees into wt-managed stash refs before conversion.
- `--remove-extra` preserves non-selected worktree directories under a sibling `<project>-preserved-worktrees/`
  directory, then unregisters them from Git.
- Dirty files larger than 4 MiB require an interactive confirmation before they are stashed into Git objects.
- Refuse unexpected project-root files that could collide with moved checkout files.

### Internal operation plans

- All mutating commands persist an operation plan before touching Git, filesystem, config, or SQLite state.
- `init` and `deinit` expose a user-facing two-step `--plan` / `--apply-plan <id>` workflow because they rewrite repository topology.
- Lower-risk operations keep the plan stage internal by default and mark plans `applied` or `failed` in the global transaction DB.
- Internal plans are recorded for `new`, `clone`, `add`, template rollout, `remove`, `fetch`, stash save/apply/pop/drop,
  config init/set, and doctor state writes.
- Move checkout files from the selected worktree to the project root.
- Move `.bare/` back to `.git/`, disable `core.bare`, and rebuild the index with `git reset --mixed HEAD`.
- Move local wt state from `.wt/` to `.git/worktree-py/`.

### `wt doctor`

- Confirm `.bare/`, `.git`, and `.wt/repo.db` exist and are usable.
- Compare registered worktree paths to configured branch path mapping.
- Warn about missing worktree directories and missing stash refs.
- Inspect every worktree using Git's own path resolution:
  - `.git` file presence and `gitdir:` format.
  - `git rev-parse --git-dir`.
  - `git rev-parse --git-common-dir`, which must resolve to `<project>/.bare`.
  - `git rev-parse --git-path index`.
  - `git rev-parse --git-path hooks` and `core.hooksPath`.
- Diagnose pre-commit style hooks:
  - warn when `.pre-commit-config.yaml` exists but `hooks/pre-commit` is missing.
  - warn when `hooks/pre-commit` exists but is not executable.
- Warn when normal Git stash entries exist outside wt-managed stash refs.
- Refresh SQLite diagnostic tables on each run:
  - `worktree_snapshots`
  - `doctor_findings`
- Exit success only when no issues are found.

### `wt stash`

- Store stash metadata in `.wt/repo.db`.
- Store actual stash objects as Git refs under `refs/wt-stash/<id>`.
- `save [name] [-u] [-m message] [-t tag]...` saves dirty tracked changes, optionally untracked files, and prints the stash id.
- Large untracked files over 4 MiB are stored in wt CAS instead of Git stash objects, then restored on apply/pop.
- `list [-q query] [-b branch] [-t tag]` shows id, name, branch, base commit, timestamp, flags, source, and tags.
- `search <query> [-b branch] [-t tag]` searches stash metadata.
- `show <selector>` shows stash details.
- `apply <selector>` applies a stash and marks it applied.
- `apply <id> --dropped` explicitly recovers a dropped stash by id.
- `pop <selector>` applies then hides the stash from normal listings while keeping its backend ref and CAS recoverable.
- `drop <selector>` hides the stash from normal listings while keeping its backend ref and CAS recoverable.
- Selectors may be exact ids, unique id prefixes, or unique names.
- `wt remove -f <branch>` creates stashes with `source = "remove"` and tags including `auto`, `remove`, and the branch.

Initial schema:

```sql
CREATE TABLE stashes (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  branch TEXT,
  base_commit TEXT NOT NULL,
  stash_ref TEXT NOT NULL UNIQUE,
  worktree_path TEXT,
  message TEXT,
  include_untracked INTEGER NOT NULL CHECK (include_untracked IN (0, 1)),
  status_summary TEXT NOT NULL,
  tags TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT 'manual',
  created_at TEXT NOT NULL,
  applied_at TEXT,
  dropped_at TEXT
);
```

### `wt config`

- `init [--scope global|tracked|local] [--force]` creates a config file.
- `path [--scope global|tracked|local]` prints a config path.
- `sources` shows loaded config sources for the current context.
- `show` prints the effective merged config as TOML.
- `get <dotted-key>` prints an effective value.
- `set <dotted-key> <value> [--scope global|tracked|local]` writes a TOML value to the selected config file.

Default config:

```toml
branch_path_style = "nested"
flat_separator = "_"
default_remotes = "prompt"

[normal]
enabled = true
worktree_root_style = "sibling-dash"
worktree_root = "${repo_parent}/${repo_name}-worktrees"
state_dir = ".git/worktree-py"

[bare]
state_dir = ".wt"

[stash]
auto_include_untracked_on_remove = true
default_tags = ["auto"]

[doctor]
record_snapshots = true
warn_git_stash = true
warn_precommit = true

[hooks]
trust_mode = "prompt"

[remotes]
```

Diagnostic schema:

```sql
CREATE TABLE worktree_snapshots (
  path TEXT PRIMARY KEY,
  branch TEXT,
  head TEXT,
  git_file TEXT,
  git_dir TEXT,
  common_dir TEXT,
  index_path TEXT,
  hooks_path TEXT,
  hooks_path_config TEXT,
  is_current INTEGER NOT NULL CHECK (is_current IN (0, 1)),
  is_dirty INTEGER NOT NULL CHECK (is_dirty IN (0, 1)),
  captured_at TEXT NOT NULL
);

CREATE TABLE doctor_findings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  severity TEXT NOT NULL,
  code TEXT NOT NULL,
  message TEXT NOT NULL,
  path TEXT,
  captured_at TEXT NOT NULL
);

CREATE TABLE cas_objects (
  algo TEXT NOT NULL,
  digest TEXT NOT NULL,
  size INTEGER NOT NULL,
  path TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (algo, digest)
);

CREATE TABLE stash_files (
  stash_id TEXT NOT NULL,
  original_path TEXT NOT NULL,
  kind TEXT NOT NULL,
  algo TEXT,
  digest TEXT,
  size INTEGER,
  mode INTEGER,
  mtime REAL,
  PRIMARY KEY (stash_id, original_path),
  FOREIGN KEY (stash_id) REFERENCES stashes(id)
);
```

## Hooks

Hooks run from project config only when `wt add` is invoked from inside an existing worktree.

Supported hook actions:

- `copy`: copy files/directories from source worktree to target worktree.
- `symlink`: create symlinks in target pointing back to source paths.
- `run`: execute commands in the target worktree.

Hook permission storage:

```text
~/.local/share/worktree-py/hook-dirs.toml
```

Unknown projects prompt once. Denied projects skip hooks.

## xonsh Integration

The CLI must print machine-consumable worktree paths to stdout for commands that create or locate worktrees. Human diagnostics should go to stderr.

Expected helper pattern:

```python
@aliases.register("wta")
def _wta(args, stdin=None):
    path = $(wt a @(args)).strip()
    if path:
        cd @(path)
```

Keep `wt` shorthand aliases stable so shell helpers can remain small.

## Existing Dotfiles Helper Ideas

Useful ideas from `~/dotfiles/uvscripts/worktree.py`:

- Optional IDE launch after creation.
- Branch name normalization for ergonomic ad hoc worktrees.
- Fallback base branch selection for non-bare repos.
- Rich status panels for interactive sessions.

These should be treated as inspiration, not a direct copy requirement. The primary tool should remain compatible with the bare-layout `wt` behavior above.

## License Posture

This repo is MIT licensed. Implementation should be written from this spec, Git documentation, and the desired xonsh workflow.
