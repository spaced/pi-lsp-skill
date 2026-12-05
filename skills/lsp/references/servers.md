# Language servers

Built-in defaults (binary must be on PATH):

| Language | Extensions | Server |
|---|---|---|
| typescript / javascript (+react) | .ts .tsx .js .jsx .mts .cts .mjs .cjs | `tsc --lsp -stdio` (typescript@7 native) |
| python | .py | `pyright-langserver --stdio` |
| rust | .rs | `rust-analyzer` |
| go | .go | `gopls serve` |
| java | .java | `jdtls` |
| scala | .scala | `metals` |
| c / cpp | .c .h .cpp .cc .hpp | `clangd` |
| csharp | .cs | `csharp-ls` |
| ruby | .rb | `solargraph stdio` |
| kotlin | .kt .kts | `kotlin-language-server stdio` |
| elixir | .ex .exs | `elixir-ls` |
| lua | .lua | `lua-language-server` |
| bash | .sh .bash .zsh | `bash-language-server start --stdio` |
| swift | .swift | `sourcekit-lsp` |
| zig | .zig | `zls` |
| php | .php | `phpactor language-server` |
| html / css / json | .html .htm .css .json | `vscode-{html,css,json}-language-server --stdio` |
| vue | .vue | `volar` |

## Configuration

Two config files, same shape, project wins over global:

- global: `lsp.json` in your pi agent dir (`~/.pi/agent/lsp.json`)
- project: `.pi-lsp.json` in the project root

```json
{
  "servers": {
    "python": {
      "command": "pyright-langserver",
      "args": ["--stdio"],
      "env": {"PYRIGHT_PYTHON": "/usr/bin/python3"},
      "initializationOptions": {},
      "settings": {}
    }
  }
}
```

- `command` + `args`: replace the built-in binary/args.
- `env`: extra environment for the server process.
- `initializationOptions`: sent in the `initialize` request.
- `settings`: served in response to `workspace/configuration` requests (used by e.g. pyright for `python.analysis.*`-style sections, gopls for `gopls.*`).

## Install hints

- typescript: `npm i -g typescript@7.0.2` (built-in LSP: `tsc --lsp -stdio`)
- python: `npm i -g pyright`
- rust: `rustup component add rust-analyzer`
- go: `go install golang.org/x/tools/gopls@latest`
- c/cpp: `clangd` from your distro or llvm
- scala: `metals` launcher from https://metals.epfl.ch
- java: `jdtls` (Eclipse.jdt.ls release or distro package)
