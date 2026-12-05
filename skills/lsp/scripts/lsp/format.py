"""Format daemon results as compact human-readable text for the model."""
import os

from .daemon import uri_to_path


def _rel(root, path):
    try:
        return os.path.relpath(path, root)
    except ValueError:
        return path


def _loc(root, loc):
    line = loc.get("range", {}).get("start", {})
    return "%s:%d:%d" % (_rel(root, uri_to_path(loc.get("uri", ""))), line.get("line", 0) + 1, line.get("character", 0) + 1)


def locations(root, result):
    if not result:
        return "(no results)"
    if isinstance(result, dict):
        result = [result]
    return "\n".join(_loc(root, l) for l in result)


def hover(root, result):
    if not result:
        return "(no hover)"
    contents = result.get("contents")
    if isinstance(contents, dict):
        text = contents.get("value", "")
    elif isinstance(contents, list):
        text = "\n".join(c.get("value", "") if isinstance(c, dict) else str(c) for c in contents)
    else:
        text = str(contents)
    return text.strip() or "(no hover)"


def _diag_line(d):
    rng = d.get("range", {})
    start, end = rng.get("start", {}), rng.get("end", {})
    return "%d:%d-%d:%d %s %s" % (
        start.get("line", 0) + 1, start.get("character", 0) + 1,
        end.get("line", 0) + 1, end.get("character", 0) + 1,
        d.get("severity", 0), d.get("message", ""),
    )


def diagnostics(root, result):
    """result: [diag] for one file, or {path: [diag]} for the workspace."""
    if not result:
        return "(no diagnostics)"
    if isinstance(result, list):
        return "\n".join(_diag_line(d) for d in result)
    out = []
    for path, diags in result.items():
        for d in diags:
            out.append("%s %s" % (_rel(root, path), _diag_line(d)))
    return "\n".join(out) if out else "(no diagnostics)"


def symbols(root, result):
    if not result:
        return "(no symbols)"
    lines = []

    def walk(sym, depth):
        name = sym.get("name", "?")
        kind = sym.get("kind", 0)
        rng = sym.get("range", sym.get("location", {}).get("range", {}))
        start = rng.get("start", {})
        lines.append("%s%s [kind=%d] %d:%d" % ("  " * depth, name, kind, start.get("line", 0) + 1, start.get("character", 0) + 1))
        for child in sym.get("children") or []:
            walk(child, depth + 1)

    for sym in result:
        walk(sym, 0)
    return "\n".join(lines)


def rename(root, result):
    if not result:
        return "(no edits)"
    edits = result.get("changes")  # {uri: [edit]}
    if edits is None and isinstance(result.get("textDocument"), list):  # {textDocument: [edit]}
        edits = {result.get("uri", ""): result["textDocument"]}
    if edits is None and isinstance(result.get("documentChanges"), list):  # [{textDocument: {uri}, edits: [..]}]
        edits = {}
        for change in result["documentChanges"]:
            td = change.get("textDocument") or {}
            uri = td.get("uri")
            if uri and change.get("edits") is not None:
                edits[uri] = change["edits"]
    if not edits:
        return "(no edits)"
    lines = []
    for uri, file_edits in edits.items():
        path = _rel(root, uri_to_path(uri))
        for e in file_edits:
            rng = e.get("range", {})
            start, end = rng.get("start", {}), rng.get("end", {})
            lines.append("%s %d:%d-%d:%d => %r" % (
                path, start.get("line", 0) + 1, start.get("character", 0) + 1,
                end.get("line", 0) + 1, end.get("character", 0) + 1, e.get("newText", "")))
    return "\n".join(lines)


def code_actions(root, result):
    if not result:
        return "(no code actions)"
    lines = []
    for a in result:
        title = a.get("title", "?")
        kind = a.get("kind", "")
        edit = a.get("edit")
        if edit and edit.get("changes"):
            count = sum(len(v) for v in edit["changes"].values())
        elif edit and isinstance(edit.get("documentChanges"), list):
            count = len(edit["documentChanges"])
        else:
            count = 0
        lines.append("%s [kind=%s, edits=%d]" % (title, kind, count))
    return "\n".join(lines)


def completions(root, result):
    if not result:
        return "(no completions)"
    items = result.get("items") if isinstance(result, dict) else result
    if not items:
        return "(no completions)"
    lines = []
    for item in items[:50]:
        label = item.get("label", "?")
        kind = item.get("kind", 0)
        detail = item.get("detail", "")
        lines.append("%s [kind=%d]%s" % (label, kind, " " + detail if detail else ""))
    more = len(items) - 50
    if more > 0:
        lines.append("(%d more)" % more)
    return "\n".join(lines)


def status(result):
    lines = [
        "language: %s" % result.get("language"),
        "server: %s" % " ".join(result.get("server", [])),
        "root: %s" % result.get("root"),
        "ready: %s" % result.get("ready"),
        "uptime_s: %s" % result.get("uptime_s"),
    ]
    docs = result.get("documents") or {}
    if docs:
        lines.append("diagnostics: " + ", ".join("%s(%d)" % (k, v) for k, v in docs.items()))
    return "\n".join(lines)
