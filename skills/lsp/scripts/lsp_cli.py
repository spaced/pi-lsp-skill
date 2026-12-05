"""lsp_cli.py — drive a lazily-started LSP language server from the shell.

Stdlib-only. One daemon per project+language, started on first use, kept warm
between invocations, idle-shutdown after LSP_SKILL_IDLE seconds (default 900).

See SKILL.md for usage. Exit codes: 0 ok, 1 error, 2 no results.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lsp import client, config, format as fmt  # noqa: E402

EXIT_NO_RESULTS = 2


def _no_results(text):
    return text.startswith("(no ")


def cmd(args, root, language):
    server = config.resolve_server(language, root)
    sock = client.ensure_daemon(language, root, server, init_timeout=args.timeout)
    payload = {"cmd": args.command, "timeout": args.timeout}
    if getattr(args, "file", None):
        payload["file"] = args.file
    for name in ("line", "col", "end_line", "end_col", "settle", "query", "new_name"):
        if getattr(args, name, None) is not None:
            payload[name] = getattr(args, name)
    if getattr(args, "workspace", False):
        payload["workspace"] = True
    result = client.send_command(sock, payload, timeout=args.timeout)
    formatters = {
        "diagnostics": lambda r: fmt.diagnostics(root, r),
        "hover": lambda r: fmt.hover(root, r),
        "definition": lambda r: fmt.locations(root, r),
        "references": lambda r: fmt.locations(root, r),
        "symbols": lambda r: fmt.symbols(root, r),
        "rename": lambda r: fmt.rename(root, r),
        "code-actions": lambda r: fmt.code_actions(root, r),
        "completions": lambda r: fmt.completions(root, r),
        "status": lambda r: fmt.status(r),
    }
    text = formatters[args.command](result)
    print(text)
    return EXIT_NO_RESULTS if _no_results(text) else 0


def build_parser():
    p = argparse.ArgumentParser(prog="lsp_cli.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", default=os.getcwd(), help="project root (default: cwd)")
    p.add_argument("--language", default=None,
                   help="override language (default: file extension, then project markers)")
    p.add_argument("--timeout", type=float, default=120.0, help="seconds (default: 120)")
    sub = p.add_subparsers(dest="command", required=True)

    def add_pos(name, help_text):  # noqa: ANN001
        def deco(fn):
            fn.add_argument(name, help=help_text)
            return fn
        return deco

    sp = sub.add_parser("diagnostics", help="diagnostics for a file, or all open files without --file")
    sp.add_argument("file", nargs="?", default=None)
    sp.add_argument("--settle", type=float, default=10.0, help="max seconds to wait for first publish (default: 10)")

    for name, help_text in (
        ("hover", "hover info at position"),
        ("definition", "go to definition"),
        ("references", "find references"),
    ):
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument("file")
        sp.add_argument("line", type=int, help="1-based line")
        sp.add_argument("col", type=int, help="1-based column")

    sp = sub.add_parser("symbols", help="document symbols, or workspace symbols with --workspace")
    sp.add_argument("file", nargs="?", default=None)
    sp.add_argument("--workspace", action="store_true", help="search workspace symbols")
    sp.add_argument("--query", default="", help="workspace symbol query")

    sp = sub.add_parser("rename", help="preview rename (edits only, not applied)")
    sp.add_argument("file")
    sp.add_argument("line", type=int)
    sp.add_argument("col", type=int)
    sp.add_argument("new_name")

    sp = sub.add_parser("code-actions", help="quick fixes / refactorings at position or line range")
    sp.add_argument("file")
    sp.add_argument("line", type=int)
    sp.add_argument("col", type=int)
    sp.add_argument("end_line", type=int, nargs="?", default=None)
    sp.add_argument("end_col", type=int, nargs="?", default=None)

    sp = sub.add_parser("completions", help="completion items at position")
    sp.add_argument("file")
    sp.add_argument("line", type=int)
    sp.add_argument("col", type=int)

    sub.add_parser("status", help="daemon and server status")
    sub.add_parser("stop", help="stop the daemon for this language")
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "__daemon":
        from lsp.daemon import main as daemon_main
        daemon_main(argv[1:])
        return
    args = build_parser().parse_args(argv)
    root = os.path.abspath(args.root)
    # stop must work even where no language can be inferred: it kills every
    # daemon socket under this root, not just one language
    if args.command == "stop":
        print("stopped" if client.stop_daemon(root) else "not running")
        return
    language = args.language
    if not language:
        file = getattr(args, "file", None)
        if file:
            language = config.language_for_path(file)
        if not language:
            language = config.language_for_root(root)
    if not language:
        print("error: cannot infer language; pass --language", file=sys.stderr)
        sys.exit(1)
    try:
        sys.exit(cmd(args, root, language))
    except (RuntimeError, OSError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
