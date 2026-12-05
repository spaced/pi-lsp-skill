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
the language you use. See the tables below; server config comes from `lsp.json`
in the pi agent dir and `.pi-lsp.json` in the project root, same as the LSP
extension.

## Supported language servers

The tool itself has no server dependencies — it is stdlib Python. A language
server is required only for the languages you actually use: each language
maps to a default server binary that must be on PATH, started lazily the
first time that language is queried in a project. If a binary is missing the
command fails with "no language server configured"; install the server for
whatever language(s) your projects use.

| Language | Server (default command) | Install |
|---|---|---|
| TypeScript / JavaScript (+react) | `tsc --lsp -stdio` | `npm i -g typescript@7` |
| Python | `pyright-langserver --stdio` | `npm i -g pyright` |
| Go | `gopls serve` | `go install golang.org/x/tools/gopls@latest` |
| Rust | `rust-analyzer` | `rustup component add rust-analyzer` |
| Java | `jdtls` | [Eclipse jdt.ls release](https://projects.eclipse.org/projects/eclipse.jdt.ls/downloads) or distro package |
| Scala | `metals` | `cs install metals` (needs a JVM) |
| C / C++ | `clangd` | distro package (e.g. `apt install clangd`) |
| C# | `csharp-ls` | `dotnet tool install -g csharp-ls` |
| Ruby | `solargraph stdio` | `gem install solargraph` |
| Kotlin | `kotlin-language-server stdio` | [kotlin-language-server releases](https://github.com/georgewfraser/kotlin-language-server) |
| Elixir | `elixir-ls` | [elixir-ls releases](https://github.com/elixir-lsp/elixir-ls) |
| Lua | `lua-language-server` | [lua-language-server releases](https://github.com/LuaLS/lua-language-server) |
| Bash | `bash-language-server start --stdio` | `npm i -g bash-language-server` |
| Swift | `sourcekit-lsp` | Swift toolchain (Linux tarball / Xcode) |
| Zig | `zls` | [zls releases](https://github.com/zigtools/zls) |
| PHP | `phpactor language-server` | `composer global require phpactor/language-server` |
| HTML / CSS / JSON | `vscode-{html,css,json}-language-server --stdio` | `npm i -g vscode-langservers-extracted` |
| Vue | `volar` | `npm i -g volar` |

## Configuration

Server config is optional — the built-in defaults above work when the binary
is on PATH. To override a default, create one of:

- `~/.pi/agent/lsp.json` — global, applies to every project
- `.pi-lsp.json` in the project root — project, wins over the global file

Both files share the same shape; keys merge per-language, and `command` +
`args` replace the built-in binary and arguments together. A working global
`lsp.json` (metals needs JAVA_HOME pointing at a JDK, which the daemon does
not inherit from shell init):

```json
{
  "servers": {
    "scala": {
      "command": "metals",
      "args": [],
      "env": {
        "JAVA_HOME": "/home/pi-user/.sdkman/candidates/java/current"
      },
      "settings": {
        "metals": {
          "autoImportBuild": "all"
        }
      }
    }
  }
}
```

A minimal override that only redirects the binary:

```json
{
  "servers": {
    "typescript": {
      "command": "typescript-language-server",
      "args": ["--stdio"]
    }
  }
}
```

- `command`, `args`: replace the default binary/arguments.
- `env`: extra environment variables for the server process.
- `initializationOptions`: sent verbatim in the `initialize` request.
- `settings`: answered back on `workspace/configuration` requests — this is
  how server-specific options reach the server (e.g. pyright's
  `python.analysis.*`, gopls' `gopls.*`).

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