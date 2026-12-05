# Changelog

## [0.1.0] - 2025-12-08

Initial release as a git-installable pi package.

- `skills/lsp`: LSP skill driving `lsp_cli.py` (diagnostics, hover, definition,
  references, symbols, rename preview, code actions, completions) via a lazily
  started per-project daemon.
- `extensions/lsp-autodiagnostics.ts`: appends errors/warnings from
  `diagnostics <file>` to the result of every successful `edit`/`write` of a
  supported code file (15 s cap, silent on failure).