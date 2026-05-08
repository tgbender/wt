# worktree-py

Python Git worktree manager using a bare repository pattern. Clone once, check out many.

This project is intended to provide a `wt` command with established shorthand commands, a Typer CLI, Rich/prompt-toolkit interactive flows, and system `git` as the source of truth.

## Status

Initial Python implementation is in place following [docs/SPEC.md](docs/SPEC.md). The CLI provides `clone`/`c`,
`new`/`n`, `add`/`a`, `remove`/`r`, `list`/`l`, `fetch`/`f`, `init`, `doctor`, and SQLite-backed
`stash` management. Config is layered from XDG global TOML, optional tracked project TOML, and local untracked
project TOML.

## Intended Usage

```sh
wt c git@git.host:user/project.git
cd project/main
wt a feature/auth -b
wt l
wt r feature/auth -b
```

```sh
wt stash save auth-wip -u
wt stash list
wt stash search auth
wt stash apply auth-wip
wt r                   # select a worktree interactively
wt r feature/auth -f      # auto-saves dirty changes into .wt/repo.db-backed stash metadata
wt r feature/auth --discard
wt init --plan
wt init --apply -y
wt abort
wt config show
wt config set branch_path_style flat
wt deinit --plan
wt deinit --apply -y
wt deinit --stash-dirty --remove-extra -y
wt doctor
```

Project-local templates can be placed under `.wt/templates/`; files there are copied into newly added worktrees
without overwriting existing files.

Large untracked files over 4 MiB are stored outside Git stash objects in wt CAS under `.wt/objects/sha256/` and
restored by `wt stash apply` / `wt stash pop`. `wt stash drop` and `wt stash pop` hide stashes from default
listings but keep backend refs and CAS data recoverable with `wt stash apply <id> --dropped`.

## Development

```sh
mise run setup
mise run check
```

## Packaging

The PyPI distribution is `tgbender-wt`; it installs the `wt` command.

## License

MIT.
