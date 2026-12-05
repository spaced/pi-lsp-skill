# Command reference

All examples use `lsp_cli.py` with the global flags shown where relevant.
Global flags: `--root <dir>` (default cwd), `--language <lang>`, `--timeout <s>` (default 120).
Exit codes: 0 ok, 1 error, 2 no results.

## diagnostics

```
lsp_cli.py diagnostics [file] [--settle <s>]
```

- With `file`: opens/re-syncs the file, waits up to `--settle` seconds (default 10) for the server's first publish, prints its diagnostics.
- Without `file`: prints diagnostics for all files the server has published so far.
- Output per diagnostic: `line:col-endline:endcol severity message` (1-based). Severity: 1=error, 2=warning, 3=info, 4=hint.
- The daemon re-syncs a document whenever the file on disk changed (mtime+size), so diagnostics always reflect the current file.

## hover

```
lsp_cli.py hover <file> <line> <col>
```

Prints the hover text (type, signature, docs) as plain text. `(no hover)` if the server returns nothing.

## definition / references

```
lsp_cli.py definition <file> <line> <col>
lsp_cli.py references <file> <line> <col>
```

Output: one `path:line:col` per location (paths relative to the project root). `references` includes the declaration.

## symbols

```
lsp_cli.py symbols <file>                    # document symbols
lsp_cli.py symbols --workspace --query <q>   # workspace symbols
```

Output: indented tree, `name [kind=N] line:col`. Kind numbers are LSP SymbolKind (12=function, 13=variable, 5=class, 6=method, ...).

## rename

```
lsp_cli.py rename <file> <line> <col> <new_name>
```

Preview only. Output: one line per edit, `path line:col-endline:endcol => 'newText'`.
Apply the edits with the edit tool, then run `diagnostics`.

## code-actions

```
lsp_cli.py code-actions <file> <line> <col> [end_line end_col]
```

Quick fixes and refactorings at a position or line range. Output: `title [kind=..., edits=N]`.
The server only returns actions for the exact error range in many cases — use the range from `diagnostics` output. To apply, re-request via the daemon is not supported; use the listed title to guide a manual edit.

## completions

```
lsp_cli.py completions <file> <line> <col>
```

Up to 50 items: `label [kind=N] detail`.

## status / stop

```
lsp_cli.py --language <lang> status
lsp_cli.py --language <lang> stop
```

`status` prints language, server command, root, ready flag, uptime, and per-file diagnostic counts. `stop` terminates the daemon (and its server).
