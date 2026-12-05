"""Client side: lazy-start the daemon and send one command per connection.

State lives in $XDG_STATE_HOME/pi-lsp-skill/<project-slug>/sockets/<language>.sock
with .pid and .log siblings.
"""
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import time

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lsp_cli.py")


def state_dir(root):
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    # AF_UNIX paths are capped at 108 bytes on Linux, so hash the root
    digest = hashlib.md5(os.path.abspath(root).encode("utf-8")).hexdigest()[:10]
    name = os.path.basename(os.path.abspath(root)) or "root"
    return os.path.join(base, "pi-lsp-skill", "%s-%s" % (name, digest))


def socket_path(root, language):
    return os.path.join(state_dir(root), "sockets", language + ".sock")


def _read_pid(sock):
    try:
        with open(sock[: -len(".sock")] + ".pid", encoding="utf-8") as fh:
            return int(fh.read().strip())
    except (OSError, ValueError):
        return None


def _pid_alive(pid):
    if pid is None or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # kill(0) succeeds for zombies too; on Linux check the process state
    try:
        with open("/proc/%d/stat" % pid, encoding="ascii") as fh:
            state = fh.read().rsplit(")", 1)[1].split()[0]
        return state != "Z"
    except (OSError, IndexError):
        return True


def _send(sock_path, payload, timeout):
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        conn.settimeout(timeout)
        conn.connect(sock_path)
        conn.sendall(json.dumps(payload).encode("utf-8") + b"\n")
        data = b""
        while b"\n" not in data:
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
        if not data:
            raise ConnectionError("daemon closed the connection")
        return json.loads(data.split(b"\n", 1)[0].decode("utf-8", "replace"))
    finally:
        conn.close()


def ping(sock_path, timeout=2.0):
    try:
        resp = _send(sock_path, {"id": 0, "cmd": "ping"}, timeout)
        return bool(resp.get("ok"))
    except (OSError, ValueError, ConnectionError):
        return False


def ensure_daemon(language, root, server, init_timeout=120.0):
    """Return the socket path, starting the daemon if needed (lazy)."""
    sock = socket_path(root, language)
    if not server.get("command"):
        raise RuntimeError(
            "no language server configured for %r. Set it in .pi-lsp.json "
            "(project) or lsp.json in your pi agent dir." % language
        )
    if ping(sock):
        return sock
    if _pid_alive(_read_pid(sock)):
        # daemon exists but is still initializing; wait for it to answer
        deadline = time.time() + init_timeout
        while time.time() < deadline:
            if ping(sock, timeout=3.0):
                return sock
            time.sleep(0.5)
        raise RuntimeError("daemon for %s did not become ready in %ds (see %s.log)"
                           % (language, int(init_timeout), sock[: -len(".sock")]))
    os.makedirs(os.path.dirname(sock), exist_ok=True)
    log_path = sock[: -len(".sock")] + ".log"
    env = dict(os.environ)
    env.update(server.get("env") or {})
    if server.get("initializationOptions") is not None:
        env["LSP_SKILL_INIT_OPTIONS"] = json.dumps(server["initializationOptions"])
    if server.get("settings") is not None:
        env["LSP_SKILL_SETTINGS"] = json.dumps(server["settings"])
    log_fh = open(log_path, "a", encoding="utf-8")
    log_fh.write("\n=== %s starting daemon: %s ===\n"
                 % (time.strftime("%Y-%m-%dT%H:%M:%S"), " ".join([server["command"]] + server.get("args", []))))
    log_fh.flush()
    proc = subprocess.Popen(
        [sys.executable, SCRIPT, "__daemon", sock, language, root, server["command"]] + list(server.get("args", [])),
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=log_fh,
        stderr=log_fh,
        start_new_session=True,
    )
    log_fh.close()
    print("lsp-skill: starting %s server (first use, may take a while)..." % language, file=sys.stderr)
    deadline = time.time() + init_timeout
    while time.time() < deadline:
        if ping(sock, timeout=3.0):
            return sock
        if proc.poll() is not None:  # daemon process itself is gone
            time.sleep(0.1)  # let stderr flush to the log
            with open(log_path, encoding="utf-8", errors="replace") as fh:
                tail = "".join(fh.readlines()[-15:])
            raise RuntimeError("daemon for %s died during startup:\n%s" % (language, tail))
        time.sleep(0.5)
    raise RuntimeError("daemon for %s did not become ready in %ds (see %s.log)"
                       % (language, int(init_timeout), log_path))


def send_command(sock, payload, timeout=120.0):
    resp = _send(sock, {"id": 1, **payload}, timeout)
    if not resp.get("ok"):
        raise RuntimeError(resp.get("error") or "unknown daemon error")
    return resp.get("result")


def stop_daemon(root):
    """SIGTERM every daemon whose socket lives under this root."""
    sock_dir = os.path.join(state_dir(root), "sockets")
    try:
        names = sorted(os.listdir(sock_dir))
    except OSError:
        return False
    stopped = False
    for name in names:
        if not name.endswith(".sock"):
            continue
        pid = _read_pid(os.path.join(sock_dir, name))
        if pid is None or not _pid_alive(pid):
            continue
        os.kill(pid, signal.SIGTERM)
        # wait for the daemon to actually exit, so a follow-up ensure_daemon
        # cannot see its still-dying .pid and block waiting for it to "become ready"
        deadline = time.time() + 5.0
        while time.time() < deadline and _pid_alive(pid):
            time.sleep(0.05)
        stopped = True
    return stopped
