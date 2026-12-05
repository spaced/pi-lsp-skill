---
name: lsp
description: "Semantic code intelligence via LSP language servers (TypeScript, JavaScript, Python, Rust, Go, C/C++, Java, Scala, YAML, JSON). Use for ANY coding task in these languages: after writing or editing a file, ALWAYS run `diagnostics` to catch type errors before declaring the task done or moving on — it takes under a second and is more reliable than re-reading the code. Also use for hover/type info, go-to-definition, references, symbols, rename preview, code actions, completions — any symbol question grep cannot answer."
---

# LSP

Drives a real LSP language server (pyright, tsc, rust-analyzer, gopls, clangd, metals, ...) through `scripts/lsp_cli.py`. No LSP tools are registered — you run it via the shell.

## How it works

- The first command for a project+language **lazily starts a daemon** that holds the language server. A notice on stderr tells you this is happening; heavy servers (metals, jdtls) can take 30-60s to become ready — the command blocks until ready.
- The daemon stays warm between commands, so subsequent calls are fast. It shuts itself down after 15 minutes idle.
- If the server dies, the next command starts a fresh daemon automatically.
- State: `~/.local/state/pi-lsp-skill/<name>-<hash>/sockets/<language>.{sock,pid,log}` (hash identifies the project root). The `.log` file is the place to look when something misbehaves.

## Commands

All commands take the file as a path relative to the project root (or absolute). Lines and columns are 1-based.

```bash
S=scripts/lsp_cli.py   # relative to this skill directory

python3 $S diagnostics <file>        # errors/warnings for a file
python3 $S diagnostics               # all files with diagnostics
python3 $S hover <file> <line> <col> # type/signature/docs at position
python3 $S definition <file> <line> <col>
python3 $S references <file> <line> <col>
python3 $S symbols <file>            # document symbol tree
python3 $S symbols --workspace --query <name>
python3 $S rename <file> <line> <col> <new_name>   # preview only, never applied
python3 $S code-actions <file> <line> <col> [end_line end_col]
python3 $S completions <file> <line> <col>
python3 $S --language <lang> status  # daemon/server health
python3 $S --language <lang> stop    # stop the daemon
```

Global flags (before the subcommand): `--root <dir>` (default: cwd), `--language <lang>` (default: inferred from file extension, then project markers like package.json/go.mod), `--timeout <s>` (default 120).

Exit codes: `0` ok, `1` error (message on stderr), `2` no results.

## Guard

If no concrete task accompanies this skill (e.g. it was loaded via `/skill:lsp` with no arguments), do not start inspecting the project. Ask the user what file or symbol they want to check.

## Workflow rules

1. **After every write/edit of a code file, run `diagnostics <file>` and fix the errors it reports before moving on.** This replaces the automatic diagnostics the LSP extension used to inject.
2. Prefer LSP over grep for symbol questions: `definition`/`references` find what text search cannot (resolved imports, inheritance).
3. `rename` only prints the edits. Apply them yourself with the edit tool, then run `diagnostics`.
4. `code-actions` lists quick fixes; pick one and apply its edits manually.
5. If a command errors with "no language server configured", the server binary is missing or unconfigured — see `references/servers.md`.
6. If a command hangs or the daemon misbehaves: `status`, then read the `.log` file, then `stop` and retry. See `references/troubleshooting.md`.

## Output formats

- locations: `path:line:col`
- diagnostics: `line:col-endline:endcol severity message` (severity 1=error 2=warning 3=info 4=hint)
- symbols: indented tree, `name [kind=N] line:col`
- rename: `path line:col-endline:endcol => 'newText'` per edit

See `references/commands.md` for every option and output detail, `references/servers.md` for the per-language server map and configuration.
