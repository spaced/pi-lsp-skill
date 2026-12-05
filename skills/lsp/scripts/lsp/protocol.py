"""LSP Content-Length framing: encoder and incremental parser."""
import json


def encode(msg):
    """Encode a JSON-RPC message with a Content-Length header."""
    body = json.dumps(msg).encode("utf-8")
    return b"Content-Length: %d\r\n\r\n" % len(body) + body


class Parser:
    """Incremental parser for Content-Length framed JSON-RPC messages.

    Feed raw bytes; on_message is called once per complete message.
    Malformed frames are skipped, never raised.
    """

    def __init__(self, on_message):
        self._on_message = on_message
        self._buf = b""
        self._length = -1

    def feed(self, data):
        self._buf += data
        while True:
            if self._length < 0:
                end = self._buf.find(b"\r\n\r\n")
                if end < 0:
                    return
                header = self._buf[:end].decode("ascii", "replace")
                self._buf = self._buf[end + 4:]
                length = -1
                for line in header.split("\r\n"):
                    if line.lower().startswith("content-length:"):
                        try:
                            length = int(line.split(":", 1)[1].strip())
                        except ValueError:
                            length = -1
                if length < 0:
                    continue  # malformed header, skip it
                self._length = length
            if len(self._buf) < self._length:
                return
            body, self._buf = self._buf[: self._length], self._buf[self._length :]
            self._length = -1
            try:
                self._on_message(json.loads(body.decode("utf-8", "replace")))
            except ValueError:
                pass  # malformed JSON, skip it
