# Troubleshooting

State dir: `~/.local/state/pi-lsp-skill/<name>-<hash>/sockets/` (name = project dir name, hash = first 10 hex chars of the md5 of the absolute project root; the full path would exceed the 108-byte unix socket limit)
- `<language>.sock` — unix socket (control channel)
- `<language>.pid` — daemon pid
- `<language>.log` — daemon log: startup, server stderr, LSP log messages. **Read this first.**

## "no language server configured for 'X'"

No built-in default and no config entry. Add a `servers.X` entry to `.pi-lsp.json` or the global `lsp.json` (see servers.md).

## "daemon for X died during startup"

The error includes the log tail. Common causes:
- binary not on PATH (the log shows the spawn line; check the exact command)
- server crashed on `initialize` (missing JDK for jdtls, wrong args, ...)

## "daemon for X did not become ready in 120s"

Server is slow (metals/jdtls on a big project) or stuck. Read the log:
- still printing progress → wait and retry; raise `--timeout`
- silent → `--language X stop`, delete the state dir entry, retry

## Command hangs

1. `--language X status` (if it answers, the daemon is alive)
2. read the log
3. `--language X stop` and retry — the daemon respawns lazily

## Stale diagnostics after an edit

The daemon re-syncs on mtime+size change. If the server is slow to republish, re-run `diagnostics` with a larger `--settle`.

## Server died mid-session

The daemon exits when its server does; the next command starts a fresh one. Open documents are re-opened automatically.

## Multiple projects

Daemons are per project root (nearest `.git` ancestor of `--root`), so projects never share a server.
