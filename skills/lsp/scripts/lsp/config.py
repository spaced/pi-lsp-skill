"""Language map, default servers, and lsp.json config resolution.

Config sources, later wins:
  1. built-in DEFAULT_SERVERS
  2. lsp.json in the pi agent dir (global, same file the LSP extension reads)
  3. .pi-lsp.json in the project root
"""
import json
import os

EXT_TO_LANGUAGE = {
    ".ts": "typescript",
    ".tsx": "typescriptreact",
    ".js": "javascript",
    ".jsx": "javascriptreact",
    ".mts": "typescript",
    ".mjs": "javascript",
    ".cts": "typescript",
    ".cjs": "javascript",
    ".rs": "rust",
    ".py": "python",
    ".go": "go",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".scala": "scala",
    ".ex": "elixir",
    ".exs": "elixir",
    ".lua": "lua",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "bash",
    ".swift": "swift",
    ".zig": "zig",
    ".json": "json",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".vue": "vue",
    ".php": "php",
}

DEFAULT_SERVERS = {
    "typescript": ("tsc", ["--lsp", "-stdio"]),
    "javascript": ("tsc", ["--lsp", "-stdio"]),
    "typescriptreact": ("tsc", ["--lsp", "-stdio"]),
    "javascriptreact": ("tsc", ["--lsp", "-stdio"]),
    "rust": ("rust-analyzer", []),
    "python": ("pyright-langserver", ["--stdio"]),
    "go": ("gopls", ["serve"]),
    "java": ("jdtls", []),
    "scala": ("metals", []),
    "c": ("clangd", []),
    "cpp": ("clangd", []),
    "csharp": ("csharp-ls", []),
    "ruby": ("solargraph", ["stdio"]),
    "kotlin": ("kotlin-language-server", ["stdio"]),
    "elixir": ("elixir-ls", []),
    "lua": ("lua-language-server", []),
    "bash": ("bash-language-server", ["start", "--stdio"]),
    "php": ("phpactor", ["language-server"]),
    "swift": ("sourcekit-lsp", []),
    "zig": ("zls", []),
    "html": ("vscode-html-language-server", ["--stdio"]),
    "css": ("vscode-css-language-server", ["--stdio"]),
    "json": ("vscode-json-language-server", ["--stdio"]),
    "vue": ("volar", []),
}


def language_for_path(path):
    ext = os.path.splitext(path)[1].lower()
    return EXT_TO_LANGUAGE.get(ext)


# ponytail: first marker wins; mixed-language projects need --language
ROOT_MARKERS = (
    ("package.json", "typescript"),
    ("pyproject.toml", "python"),
    ("go.mod", "go"),
    ("build.sbt", "scala"),
    ("CMakeLists.txt", "c"),
)


def language_for_root(root):
    for marker, language in ROOT_MARKERS:
        if os.path.exists(os.path.join(root, marker)):
            return language
    return None


def agent_dir():
    return os.path.expanduser(os.environ.get("PI_CODING_AGENT_DIR") or "~/.pi/agent")


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def resolve_server(language, root):
    """Merge built-in defaults with global and project config for one language."""
    command, args = DEFAULT_SERVERS.get(language, (None, []))
    env, init_options, settings = {}, None, None
    for cfg in (
        _load_json(os.path.join(agent_dir(), "lsp.json")),
        _load_json(os.path.join(root, ".pi-lsp.json")),
    ):
        server = (cfg or {}).get("servers", {}).get(language)
        if not isinstance(server, dict):
            continue
        if server.get("command"):
            command = server["command"]
            args = list(server.get("args", []))
        if isinstance(server.get("env"), dict):
            env.update(server["env"])
        if isinstance(server.get("initializationOptions"), dict):
            init_options = server["initializationOptions"]
        if isinstance(server.get("settings"), dict):
            settings = server["settings"]
    return {
        "command": command,
        "args": args,
        "env": env,
        "initializationOptions": init_options,
        "settings": settings,
    }
