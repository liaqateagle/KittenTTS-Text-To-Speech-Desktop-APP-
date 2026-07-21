"""Sidecar entrypoint: bind an ephemeral loopback port, mint a bearer token, announce readiness
on stdout, and exit the moment the parent process disappears (stdin closes).

See plan.md section 2 "Security posture" for why this shape (port 0, random token printed once,
stdin watchdog) rather than a fixed port or no auth.
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import sys
import threading

import uvicorn

from kitten_sidecar.api import create_app
from kitten_sidecar.engine import Engine


def _stdin_watchdog() -> None:
    try:
        while sys.stdin.readline():
            pass
    except Exception:
        pass
    os._exit(0)


def main() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]

    token = secrets.token_urlsafe(32)
    engine = Engine()
    app = create_app(token=token, engine=engine)

    threading.Thread(target=_stdin_watchdog, daemon=True).start()

    # Single-line, single-emission announcement — never logged again after this.
    print(f"KITTEN_READY {json.dumps({'port': port, 'token': token})}", flush=True)

    config = uvicorn.Config(app, log_level="warning")
    server = uvicorn.Server(config)
    server.run(sockets=[sock])


if __name__ == "__main__":
    main()
