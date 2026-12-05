# pi-lsp-skill

A [pi](https://pi.dev) package that gives the agent full LSP (Language Server
Protocol) features without registering any tools. The skill's description lives
in the agent's context; when a task needs LSP the agent reads `SKILL.md` and
drives `skills/lsp/scripts/lsp_cli.py` through the shell.

The package also ships one small extension, `lsp-autodiagnostics`, which runs
`diagnostics <file>` after every successful `edit`/`write` and appends any
errors/warnings to the tool result — so type errors surface in the same turn
the edit was made. It never blocks: 15 s cap, silent on timeout, missing
server, or unsupported file.

## Contents

| Path | What |
|---|---|
| `skills/lsp/` | The LSP skill (`SKILL.md`, CLI, references) |
| `extensions/lsp-autodiagnostics.ts` | Post-edit diagnostics hook |

Both are discovered through the conventional package directories; no `pi`
manifest is needed.

## Skill commands

| Command | LSP feature |
|---|---|
| `diagnostics` | compilation errors and warnings |
| `hover` | type info and docs at a position |
| `definition` | go to definition |
| `references` | find all references |
| `symbols` | file and workspace symbol search |
| `rename` | preview rename refactoring |
| `code-actions` | quick fixes, refactorings, source actions |
| `completions` | completion suggestions at a position |

The language server runs as a per-project, per-language **daemon** that is
started lazily on the first command and kept alive for later ones.

## Install

```bash
pi install git:github.com/<you>/pi-lsp-skill@v0.1.0   # from a git remote
pi install /path/to/pi-lsp-skill                       # from a local checkout
```

Want the skill without the automatic post-edit diagnostics? Declare the
package in your settings and exclude the extension:

```json
{
  "packages": [
    { "source": "/path/to/pi-lsp-skill", "extensions": ["!extensions/lsp-autodiagnostics.ts"] }
  ]
}
```

Requirements: Python 3.9+ (stdlib only) and the language server binary for
the language you use (e.g. `metals`, `pyright-langserver`, `gopls`). Server
config comes from `lsp.json` in the pi agent dir and `.pi-lsp.json` in the
project root, same as the LSP extension.

## Usage

```bash
python3 skills/lsp/scripts/lsp_cli.py diagnostics src/main.py
python3 skills/lsp/scripts/lsp_cli.py hover src/main.py 12 5
python3 skills/lsp/scripts/lsp_cli.py definition src/main.py 12 5
python3 skills/lsp/scripts/lsp_cli.py symbols src/main.py
python3 skills/lsp/scripts/lsp_cli.py symbols --workspace --query Foo
python3 skills/lsp/scripts/lsp_cli.py --language python status
```

See `skills/lsp/references/` for every option, output format and
troubleshooting.

## License

MIT