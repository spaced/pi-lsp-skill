"""LSP daemon: holds one language server per project+language behind a unix socket.

Spawned detached by the client on first use (lazy). Clients speak JSON lines:
  request:  {"id": 1, "cmd": "hover", "file": "src/a.py", "line": 12, "col": 5}
  response: {"id": 1, "ok": true, "result": {...}}
            {"id": 1, "ok": false, "error": "..."}

The daemon tracks opened documents (re-syncing them when the file changes on
disk), collects publishDiagnostics, and answers LSP-side requests
(workspace/configuration, registerCapability) locally. When the server dies
the daemon exits; the next client command starts a fresh one.
"""
import json
import os
import selectors
import signal
import socket
import subprocess
import sys
import time
import urllib.parse

from . import protocol


def path_to_uri(path):
    return "file://" + urllib.parse.quote(os.path.abspath(path))


def uri_to_path(uri):
    if uri.startswith("file://"):
        return urllib.parse.unquote(uri[len("file://"):])
    return uri


class Daemon:
    def __init__(self, sock_path, language, root, server_cmd, server_args):
        self.sock_path = sock_path
        self.language = language
        self.root = root
        self.server_cmd = server_cmd
        self.server_args = server_args
        self.init_options = json.loads(os.environ.get("LSP_SKILL_INIT_OPTIONS") or "null")
        self.settings = json.loads(os.environ.get("LSP_SKILL_SETTINGS") or "null")
        self.proc = None
        self.write_buf = b""
        self.ready = False
        self.init_id = None
        self.next_id = 1
        self.inflight = None  # (conn, request, method)
        self.inflight_deadline = None  # hard timeout for the current LSP request
        self.diag_pull = None   # {conn, req, uri, uris, result} while workspace-pulling
        self.queue = []       # [(conn, request)]
        self.diag_wait = None  # (uri, deadline) while waiting for first publish
        self.opened = {}      # uri -> {"text", "mtime", "size"}
        self.diagnostics = {}  # uri -> [diag]
        self.diag_confirmed = {}  # uri -> (mtime, size) the cache was confirmed against
        self.pull_diags = False  # server supports LSP 3.15 pull diagnostics
        self.clients = {}     # fileno -> {"conn", "buf"}
        self.server = None
        self.sel = selectors.DefaultSelector()
        self.wake_r, self.wake_w = os.pipe()
        os.set_blocking(self.wake_r, False)
        self.idle_s = float(os.environ.get("LSP_SKILL_IDLE") or 900)
        self.idle_deadline = None
        self.init_deadline = None
        self.started = time.time()
        self.log_path = sock_path[: -len(".sock")] + ".log"
        self._signum = None
        self._stopping = False
        self._exit_code = 0

    # -- logging --

    def log(self, msg):
        line = "[%s] %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), msg)
        try:
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(line)
        except OSError:
            pass

    # -- server process --

    def spawn_server(self):
        env = dict(os.environ)
        self.proc = subprocess.Popen(
            [self.server_cmd] + self.server_args,
            cwd=self.root,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,  # own process group so we can kill it wholesale
        )
        self.parser = protocol.Parser(self.handle_server_message)
        if self.proc.stdout is None or self.proc.stderr is None:
            raise RuntimeError("server pipes unavailable")
        # non-blocking stdin: a server that stops reading must not block the loop
        self.proc.stdin.flush()
        os.set_blocking(self.proc.stdin.fileno(), False)
        self.write_buf = b""
        self.sel.register(self.proc.stdout.fileno(), selectors.EVENT_READ, "server-out")
        self.sel.register(self.proc.stderr.fileno(), selectors.EVENT_READ, "server-err")
        self.sel.register(self.wake_r, selectors.EVENT_READ, "wake")
        root_uri = path_to_uri(self.root)
        params = {
            "processId": os.getpid(),
            "capabilities": {
                "textDocument": {
                    "synchronization": {"didSave": True, "dynamicRegistration": False},
                    "hover": {"contentFormat": ["plaintext", "markdown"]},
                    "definition": {},
                    "references": {},
                    "documentSymbol": {"hierarchicalDocumentSymbolSupport": True},
                    "rename": {"prepareSupport": False},
                    "publishDiagnostics": {"relatedInformation": True},
                    "diagnostic": {},
                    "codeAction": {"codeActionLiteralSupport": {"codeActionKind": {"valueSet": []}}},
                    "completion": {"completionItem": {"snippetSupport": False}},
                },
                "workspace": {"workspaceFolders": True, "symbol": {}, "configuration": True},
            },
            "rootUri": root_uri,
            "workspaceFolders": [{"uri": root_uri, "name": os.path.basename(self.root) or self.root}],
        }
        if self.init_options is not None:
            params["initializationOptions"] = self.init_options
        self.init_id = self.next_id
        self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": self.init_id, "method": "initialize", "params": params})
        self.init_deadline = time.time() + 120
        self.log("started %s %s" % (self.server_cmd, " ".join(self.server_args)))

    def send(self, msg):
        if self.proc is None or self.proc.stdin is None or self.proc.stdin.closed:
            return False
        self.write_buf += protocol.encode(msg)
        self.flush_write()
        return True

    def flush_write(self):
        """Write queued bytes to the server's stdin without blocking; if the
        pipe is full, keep the remainder and re-arm the selector."""
        if self.proc is None or self.proc.stdin is None or self.proc.stdin.closed:
            return
        fd = self.proc.stdin.fileno()
        try:
            self.sel.unregister(fd)
        except (KeyError, ValueError):
            pass
        while self.write_buf:
            try:
                n = os.write(fd, self.write_buf)
            except BlockingIOError:
                self.sel.register(fd, selectors.EVENT_WRITE, "server-in")
                return
            except OSError:
                self.write_buf = b""
                return
            self.write_buf = self.write_buf[n:]

    # -- server messages --

    def handle_server_message(self, msg):
        if msg.get("id") is not None and not msg.get("method"):
            # response
            if msg["id"] == self.init_id:
                self.init_id = None
                self.init_deadline = None
                self.ready = True
                caps = (msg.get("result") or {}).get("capabilities") or {}
                self.pull_diags = bool(caps.get("diagnosticProvider"))
                self.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
                self.log("initialized")
                self.pump_queue()
                return
            if self.inflight and msg["id"] == self.inflight[2]:
                self.complete(self.inflight, msg)
            return
        method = msg.get("method")
        if method is None:
            return
        if msg.get("id") is not None:
            # server-initiated request
            if method == "workspace/configuration":
                items = (msg.get("params") or {}).get("items") or []
                result = []
                for item in items:
                    section = item.get("section")
                    result.append(self.settings.get(section) if isinstance(self.settings, dict) and section in self.settings else {})
                self.send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
            else:
                self.send({"jsonrpc": "2.0", "id": msg["id"], "result": None})
            return
        # notification
        if method == "textDocument/publishDiagnostics":
            uri = (msg.get("params") or {}).get("uri")
            if uri:
                self.diagnostics[uri] = (msg.get("params") or {}).get("diagnostics") or []
                if (
                    self.diag_wait
                    and self.diag_wait[0] == uri
                    and self.inflight
                    and self.inflight[1].get("cmd") == "diagnostics"
                ):
                    op = self.opened.get(uri)
                    if op:
                        # this publish is for the content we just synced, so the
                        # cache is now confirmed against it
                        self.diag_confirmed[uri] = (op["mtime"], op["size"])
                    self.complete(self.inflight, {"result": self.diagnostics[uri]})
        elif method in ("window/logMessage", "window/showMessage"):
            self.log("server: %s" % json.dumps((msg.get("params") or {}).get("message", "")))
        elif method == "exit":
            self.stop(0)

    # -- documents --

    def ensure_opened(self, path, force=False):
        """Open or re-sync a document. Returns True if it was (re)opened now.
        force=True re-sends didChange even when the file is unchanged, making the
        server republish diagnostics for the current content."""
        uri = path_to_uri(path)
        try:
            st = os.stat(path)
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as exc:
            raise ClientError("cannot read %s: %s" % (path, exc))
        prev = self.opened.get(uri)
        if prev and not force and prev["mtime"] == st.st_mtime and prev["size"] == st.st_size:
            return False
        if prev:
            # replace the WHOLE old document: end must reach the end of the old
            # text, which we can't know from the new text alone if it shrank —
            # so track the opened line count and replace to its end
            old = self.opened[uri]
            end_line = max(old.get("lines", 0), 0)
            end_char = old.get("last_len", 0)
            self.send({
                "jsonrpc": "2.0",
                "method": "textDocument/didChange",
                "params": {
                    "textDocument": {"uri": uri, "version": prev["version"] + 1},
                    "contentChanges": [{
                        "range": {"start": {"line": 0, "character": 0},
                                  "end": {"line": end_line, "character": end_char}},
                        "text": text,
                    }],
                },
            })
        else:
            self.send({
                "jsonrpc": "2.0",
                "method": "textDocument/didOpen",
                "params": {
                    "textDocument": {"uri": uri, "languageId": self.language, "version": 1, "text": text},
                },
            })
        lines = text.splitlines()
        self.opened[uri] = {"text": text, "mtime": st.st_mtime, "size": st.st_size,
                            "version": prev["version"] + 1 if prev else 1,
                            "lines": len(lines) - 1,
                            "last_len": len(lines[-1]) if lines else 0}
        return True

    # -- client commands --

    def handle_request(self, conn, req):
        cmd = req.get("cmd")
        if cmd == "ping":
            self.reply(conn, req, True, {"ready": self.ready, "uptime_s": int(time.time() - self.started),
                                         "documents": len(self.opened)})
            return
        if cmd == "status":
            self.reply(conn, req, True, {
                "language": self.language,
                "server": [self.server_cmd] + self.server_args,
                "root": self.root,
                "ready": self.ready,
                "uptime_s": int(time.time() - self.started),
                "documents": {uri_to_path(u): len(d) for u, d in self.diagnostics.items() if d},
            })
            return
        if cmd == "shutdown":
            self.reply(conn, req, True, {})
            self.stop(0)
            return
        if not self.ready:
            # queue until the initialize handshake finishes
            self.queue.append((conn, req))
            return
        try:
            self.dispatch(conn, req)
        except ClientError as exc:
            self.reply(conn, req, False, None, str(exc))
        except Exception as exc:  # noqa: BLE001
            self.log("command %s failed: %s" % (cmd, exc))
            self.reply(conn, req, False, None, "internal error: %s" % exc)

    def dispatch(self, conn, req):
        cmd = req.get("cmd")
        file = req.get("file")
        if cmd == "diagnostics":
            if file:
                path = self.abs(file)
                uri = path_to_uri(path)
                if self.pull_diags:
                    # pull-model server (advertises diagnosticProvider): a
                    # textDocument/diagnostic request is definitive and computed
                    # on demand, so sync the document and pull immediately.
                    self.ensure_opened(path)
                    self.request(conn, req, "textDocument/diagnostic",
                                 {"textDocument": {"uri": uri}})
                    return
                touched = self.ensure_opened(path)
                if not touched:
                    st = os.stat(path)
                    if self.diag_confirmed.get(uri) == (st.st_mtime, st.st_size):
                        # cache confirmed against the current content: fresh
                        self.reply(conn, req, True, self.diagnostics.get(uri, []))
                        return
                    # cache not confirmed for this content (a prior wait may have
                    # timed out stale): force a re-sync so the server republishes
                    self.ensure_opened(path, force=True)
                # push model: wait for the server's publish for this document
                self.inflight = (conn, req, None)
                self.diag_wait = [uri, time.time() + float(req.get("settle", 10)), 0.0]
                return
            if self.pull_diags and self.opened:
                # pull model has no publish stream to aggregate: pull every
                # open document, one request at a time
                self.diag_pull = {"conn": conn, "req": req,
                                  "uris": list(self.opened), "result": {}}
                self._pull_next()
                return
            self.reply(conn, req, True, {uri_to_path(u): d for u, d in self.diagnostics.items() if d})
            return
        if not file:
            raise ClientError("missing --file")
        path = self.abs(file)
        self.ensure_opened(path)
        uri = path_to_uri(path)
        pos = {"line": int(req.get("line", 1)) - 1, "character": int(req.get("col", 1)) - 1}
        if cmd == "hover":
            result = self.request(conn, req, "textDocument/hover",
                                  {"textDocument": {"uri": uri}, "position": pos})
        elif cmd == "definition":
            result = self.request(conn, req, "textDocument/definition",
                                  {"textDocument": {"uri": uri}, "position": pos})
        elif cmd == "references":
            result = self.request(conn, req, "textDocument/references",
                                  {"textDocument": {"uri": uri}, "position": pos,
                                   "context": {"includeDeclaration": True}})
        elif cmd == "symbols":
            if req.get("workspace"):
                result = self.request(conn, req, "workspace/symbol",
                                      {"query": req.get("query", "")})
            else:
                result = self.request(conn, req, "textDocument/documentSymbol",
                                      {"textDocument": {"uri": uri}})
        elif cmd == "rename":
            result = self.request(conn, req, "textDocument/rename",
                                  {"textDocument": {"uri": uri}, "position": pos,
                                   "newName": req.get("new_name", "")})
        elif cmd == "code-actions":
            # end_line/end_col are 1-based like line/col; an omitted end_col
            # keeps the range on the same column as the start
            end_col = req.get("end_col")
            end = {"line": int(req.get("end_line") or req.get("line", 1)) - 1,
                   "character": (int(end_col) - 1) if end_col is not None else pos["character"]}
            result = self.request(conn, req, "textDocument/codeAction",
                                  {"textDocument": {"uri": uri},
                                   "range": {"start": pos, "end": end},
                                   "context": {"diagnostics": self.diagnostics.get(uri, [])}})
        elif cmd == "completions":
            result = self.request(conn, req, "textDocument/completion",
                                  {"textDocument": {"uri": uri}, "position": pos})
        else:
            raise ClientError("unknown command: %s" % cmd)

    def request(self, conn, req, method, params):
        """Send an LSP request; the response completes it via handle_server_message."""
        rid = self.next_id
        self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        self.inflight = (conn, req, rid)
        self.inflight_deadline = time.time() + float(req.get("timeout") or 120)
        self.diag_wait = None

    def _pull_next(self):
        """Issue the next textDocument/diagnostic pull of the current batch."""
        dp = self.diag_pull
        dp["uri"] = dp["uris"].pop(0)
        rid = self.next_id
        self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": rid, "method": "textDocument/diagnostic",
                   "params": {"textDocument": {"uri": dp["uri"]}}})
        self.inflight = (dp["conn"], dp["req"], rid)
        self.inflight_deadline = time.time() + float(dp["req"].get("timeout") or 120)

    def complete(self, inflight, server_msg):
        self.inflight = None
        self.inflight_deadline = None
        self.diag_wait = None
        conn, req, _rid = inflight
        if "error" in server_msg:
            err = server_msg["error"]
            if self.diag_pull is not None:
                self.diag_pull = None
            self.reply(conn, req, False, None, "%s: %s" % (err.get("code"), err.get("message")))
            self.pump_queue()
            return
        result = server_msg.get("result")
        if self.diag_pull is not None:
            # one pull of a workspace batch: cache it, continue or finish
            items = (result or {}).get("items") or []
            uri = self.diag_pull["uri"]
            self.diagnostics[uri] = items
            self.diag_pull["result"][uri] = items
            if self.diag_pull["uris"]:
                self._pull_next()
                return
            dp = self.diag_pull
            self.diag_pull = None
            self.reply(conn, req, True, {uri_to_path(u): d for u, d in dp["result"].items() if d})
            self.pump_queue()
            return
        # pull diagnostics result is {kind, items}; unwrap and cache it
        if req.get("cmd") == "diagnostics" and isinstance(result, dict) and "items" in result:
            uri = path_to_uri(self.abs(req["file"]))
            self.diagnostics[uri] = result.get("items") or []
            result = self.diagnostics[uri]
        self.reply(conn, req, True, result)
        self.pump_queue()

    def pump_queue(self):
        while self.queue and self.inflight is None and self.ready:
            conn, req = self.queue.pop(0)
            try:
                self.handle_request(conn, req)
            except Exception as exc:  # noqa: BLE001
                self.reply(conn, req, False, None, str(exc))

    def abs(self, path):
        return path if os.path.isabs(path) else os.path.join(self.root, path)

    def reply(self, conn, req, ok, result=None, error=None):
        out = {"id": req.get("id"), "ok": ok}
        if ok:
            out["result"] = result
        else:
            out["error"] = error
        try:
            conn.sendall(json.dumps(out).encode("utf-8") + b"\n")
        except OSError:
            pass

    # -- event loop --

    def _bind(self, server):
        """Bind the socket. Returns False if a live daemon already owns the
        path (concurrent spawn race) so we fail fast instead of stealing it."""
        try:
            server.bind(self.sock_path)
            return True
        except OSError:
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.settimeout(1.0)
                probe.connect(self.sock_path)
            except OSError:
                probe.close()
                # no listener: stale socket left by a dead daemon; remove + retry
                try:
                    os.unlink(self.sock_path)
                except OSError:
                    pass
                try:
                    server.bind(self.sock_path)
                    return True
                except OSError:
                    return False
            probe.close()
            return False

    def run(self):
        self.spawn_server()
        self.idle_deadline = time.time() + self.idle_s
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        if not self._bind(server):
            # a live daemon already owns this socket; fail fast instead of
            # unlinking it and orphaning the winning daemon + server
            self.log("socket %s in use by another daemon; exiting" % self.sock_path)
            server.close()
            self.stop(1)
            return
        server.listen(64)
        server.setblocking(False)
        self.server = server
        self.sel.register(server, selectors.EVENT_READ, "listen")
        try:
            with open(self.sock_path[: -len(".sock")] + ".pid", "w", encoding="utf-8") as fh:
                fh.write(str(os.getpid()))
        except OSError:
            pass
        self.install_signals()
        while not self._stopping:
            now = time.time()
            deadlines = [d for d in (self.idle_deadline, self.init_deadline, self.inflight_deadline) if d is not None]
            if self.diag_wait and self.inflight:
                deadlines.append(self.diag_wait[1])
            timeout = min(max(0.0, d - now) for d in deadlines) if deadlines else None
            try:
                events = self.sel.select(timeout)
            except OSError:
                break
            for key, _mask in events:
                data = key.data
                if data == "wake":
                    try:
                        while os.read(self.wake_r, 512):
                            pass
                    except OSError:
                        pass
                    if self._signum is not None:
                        self.stop(0)
                elif data == "listen":
                    self.accept(server)
                elif data in ("server-out", "server-err"):
                    fd = key.fileobj if isinstance(key.fileobj, int) else key.fileobj.fileno()
                    try:
                        chunk = os.read(fd, 65536)
                    except OSError:
                        chunk = b""
                    if not chunk and data == "server-out":
                        self.log("server stdout closed")
                        self.fail_pending("language server exited")
                        self.stop(1)
                        break
                    if data == "server-out":
                        self.parser.feed(chunk)
                    elif chunk:
                        self.log("server stderr: %s" % chunk.decode("utf-8", "replace").strip()[:2000])
                elif data == "server-in":
                    self.flush_write()
                else:
                    self.read_client(key)
            now = time.time()
            if self.init_deadline is not None and now >= self.init_deadline:
                self.log("init timeout")
                self.fail_pending("language server did not initialize")
                self.stop(1)
            if self.diag_wait and now >= self.diag_wait[1] and self.inflight:
                uri = self.diag_wait[0]
                # push model: no publish arrived within settle; return the last
                # cached diagnostics for the document.
                self.complete(self.inflight, {"result": self.diagnostics.get(uri, [])})
            if (self.inflight and self.inflight_deadline is not None
                    and now >= self.inflight_deadline):
                # server stuck on this request: fail it so the queue drains
                conn, req, _rid = self.inflight
                self.log("request timeout: %s" % req.get("cmd"))
                self.inflight = None
                self.inflight_deadline = None
                self.diag_wait = None
                if self.diag_pull is not None:
                    self.diag_pull = None
                self.reply(conn, req, False, None, "request timed out")
                self.pump_queue()
            if self.idle_deadline is not None and now >= self.idle_deadline:
                self.log("idle timeout")
                self.stop(0)
        self.shutdown()

    def accept(self, server):
        while True:
            try:
                conn, _addr = server.accept()
            except OSError:
                return
            conn.setblocking(False)
            self.clients[conn.fileno()] = {"conn": conn, "buf": b""}
            self.sel.register(conn, selectors.EVENT_READ, "client")
            if self.idle_deadline is not None:
                self.idle_deadline = None

    def read_client(self, key):
        info = self.clients.get(key.fileobj.fileno())
        if info is None:
            return
        fd = key.fileobj if isinstance(key.fileobj, int) else key.fileobj.fileno()
        try:
            chunk = os.read(fd, 65536)
        except OSError:
            chunk = b""
        if not chunk:
            self.drop_client(key)
            return
        info["buf"] += chunk
        while b"\n" in info["buf"]:
            line, info["buf"] = info["buf"].split(b"\n", 1)
            if not line.strip():
                continue
            try:
                req = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                self.reply(info["conn"], {"id": None}, False, None, "bad request")
                continue
            if self.inflight is None and self.ready:
                self.handle_request(info["conn"], req)
            else:
                self.queue.append((info["conn"], req))

    def drop_client(self, key):
        info = self.clients.pop(key.fileobj.fileno(), None)
        if info is None:
            return
        try:
            self.sel.unregister(key.fileobj)
        except (KeyError, ValueError):
            pass
        try:
            key.fileobj.close()
        except OSError:
            pass
        for item in list(self.queue):
            if item[0] is info["conn"]:
                self.queue.remove(item)
        if self.inflight and self.inflight[0] is info["conn"]:
            self.inflight = None
            self.inflight_deadline = None
            self.diag_wait = None
            if self.diag_pull is not None:
                self.diag_pull = None
            self.pump_queue()
        if not self.clients:
            self.idle_deadline = time.time() + self.idle_s

    def fail_pending(self, error):
        for conn, req in self.queue:
            self.reply(conn, req, False, None, error)
        self.queue.clear()
        if self.inflight:
            self.reply(self.inflight[0], self.inflight[1], False, None, error)
            self.inflight = None
        self.inflight_deadline = None
        self.diag_wait = None
        self.diag_pull = None

    def install_signals(self):
        wake_w = self.wake_w

        def on_signal(signum, _frame):
            self._signum = signum
            try:
                os.write(wake_w, b"w")
            except OSError:
                pass

        for name in ("SIGTERM", "SIGHUP", "SIGINT"):
            num = getattr(signal, name, None)
            if num is not None and signal.getsignal(num) is not signal.SIG_IGN:
                signal.signal(num, on_signal)

    def stop(self, code):
        if self._stopping:
            return
        self._stopping = True
        self._exit_code = code
        if self.proc is not None and self.proc.poll() is None:
            self.send({"jsonrpc": "2.0", "id": self.next_id, "method": "shutdown", "params": None})
            deadline = time.time() + 2
            while self.proc.poll() is None and time.time() < deadline:
                time.sleep(0.05)
            self.send({"jsonrpc": "2.0", "method": "exit", "params": None})
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
        if self.proc is not None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
            except (OSError, ProcessLookupError):
                pass

    def shutdown(self):
        for _fn, info in list(self.clients.items()):
            try:
                info["conn"].close()
            except OSError:
                pass
        self.clients.clear()
        if self.server is not None:
            try:
                self.server.close()
            except OSError:
                pass
            # only we may remove the socket: a fail-fast daemon never bound it
            for path in (self.sock_path, self.sock_path[: -len(".sock")] + ".pid"):
                try:
                    os.unlink(path)
                except OSError:
                    pass
        self.log("stopped")


class ClientError(Exception):
    pass


def main(argv):
    """argv: <socket_path> <language> <root> <server_cmd> [server_args...]"""
    sock_path, language, root, server_cmd = argv[0], argv[1], argv[2], argv[3]
    daemon = Daemon(sock_path, language, root, server_cmd, argv[4:])
    try:
        daemon.run()
    except Exception as exc:  # noqa: BLE001
        daemon.log("fatal: %s" % exc)
        daemon.shutdown()
        sys.exit(1)
    sys.exit(daemon._exit_code)


if __name__ == "__main__":
    main(sys.argv[1:])
