"""Open a single pinned SSH session through the managed cloud TCP proxy."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import os
import re
import select
import shlex
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

HOST = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\.[a-z0-9][a-z0-9-]{0,62}\.ts\.net")
USER = re.compile(r"[a-z_][a-z0-9_-]{0,30}")
BOOTSTRAP = """import hashlib, pathlib, subprocess, sys, tempfile
size, expected, limit = sys.argv[1:]
code = sys.stdin.buffer.read(int(size))
if hashlib.sha256(code).hexdigest() != expected:
    sys.exit("Incomplete worker transfer")
request = sys.stdin.buffer.read(int(limit) + 1)
if len(request) > int(limit):
    sys.exit("Request too large")
with tempfile.TemporaryDirectory() as temp:
    path = pathlib.Path(temp) / "worker.py"
    path.write_bytes(code)
    sys.exit(subprocess.run([sys.executable, "-I", "-B", str(path)], input=request).returncode)
"""


def endpoint():
    host = os.getenv("SPARK_SERVICE_HOST", "")
    user = os.getenv("SPARK_SSH_USER", "")
    pin = os.getenv("SPARK_SSH_HOSTKEY", "").split()
    if not HOST.fullmatch(host) or not USER.fullmatch(user):
        raise ValueError(
            "set SPARK_SERVICE_HOST and SPARK_SSH_USER in the private environment"
        )
    if len(pin) < 2 or pin[0] != "ssh-ed25519":
        raise ValueError("set SPARK_SSH_HOSTKEY to the verified SSH public host key")
    data = base64.b64decode(pin[1], validate=True)
    if len(data) != 51 or not data.startswith(b"\0\0\0\x0bssh-ed25519\0\0\0\x20"):
        raise ValueError("invalid Ed25519 host key")
    return f"{user}@{host}", f"{host} ssh-ed25519 {pin[1]}\n"


def relay(host):
    if not HOST.fullmatch(host):
        raise ValueError("expected a private compute hostname")
    with socket.create_connection(("proxy", 8088), timeout=12) as channel:
        channel.sendall(
            f"CONNECT {host}:22 HTTP/1.1\r\nHost: {host}:22\r\n\r\n".encode()
        )
        header = bytearray()
        while not header.endswith(b"\r\n\r\n"):
            block = channel.recv(1)
            if not block or len(header) >= 16384:
                raise OSError("invalid cloud proxy response")
            header.extend(block)
        if not re.fullmatch(
            rb"HTTP/1\.[01] 200( [^\r\n]*)?", header.split(b"\r\n", 1)[0]
        ):
            raise OSError("cloud proxy refused TCP 22")
        channel.settimeout(None)
        while True:
            for fd in select.select([0, channel.fileno()], [], [])[0]:
                if fd == 0:
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        return
                    channel.sendall(chunk)
                else:
                    chunk = channel.recv(65536)
                    if not chunk:
                        return
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()


@contextlib.contextmanager
def session(*, minutes=1, purpose=None):
    destination, public = endpoint()
    relay_path = [sys.executable, "-I", str(Path(__file__).resolve())]
    if any("%" in value or "\n" in value for value in relay_path):
        raise ValueError("use a client path without percent signs or line breaks")
    env = {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
        "HOME": "/nonexistent",
        "SHELL": "/bin/sh",
    }
    with tempfile.TemporaryDirectory(prefix="research-ssh-") as tmp:
        pin = Path(tmp) / "known_hosts"
        pin.write_text(public, encoding="ascii")
        command = ["/usr/bin/ssh", "-F", "/dev/null", "-T", "-p", "22"]
        for setting in (
            "ProxyCommand=" + shlex.join(relay_path + ["--relay", "%h"]),
            'UserKnownHostsFile="' + str(pin) + '"',
            "GlobalKnownHostsFile=/dev/null",
            "HostKeyAlgorithms=ssh-ed25519",
            "StrictHostKeyChecking=yes",
            "UpdateHostKeys=no",
            "ConnectionAttempts=1",
            "ConnectTimeout=20",
            "BatchMode=yes",
            "IdentitiesOnly=yes",
            "IdentityAgent=none",
            "ForwardAgent=no",
            "ClearAllForwardings=yes",
            "ControlMaster=no",
            "ControlPath=none",
            "ServerAliveInterval=15",
            "ServerAliveCountMax=3",
            "PasswordAuthentication=no",
            "KbdInteractiveAuthentication=no",
        ):
            command.extend(["-o", setting])
        if purpose is None:
            command.extend(
                ["-o", "PreferredAuthentications=none", "-o", "PubkeyAuthentication=no"]
            )
        else:
            if (
                not re.fullmatch("[A-Za-z0-9 _-]{2,48}", purpose)
                or not 1 <= minutes < 10**11
            ):
                raise ValueError("invalid approval purpose or duration")
            key = Path(tmp) / "session"
            subprocess.run(
                [
                    "/usr/bin/ssh-keygen",
                    "-q",
                    "-t",
                    "ed25519",
                    "-N",
                    "",
                    "-C",
                    "job",
                    "-f",
                    str(key),
                ],
                env=env,
                check=True,
            )
            command.extend(
                [
                    "-i",
                    str(key),
                    "-o",
                    "SendEnv=SPARK_MINUTES",
                    "-o",
                    "SendEnv=SPARK_PURPOSE",
                ]
            )
            env.update(SPARK_MINUTES=str(minutes), SPARK_PURPOSE=purpose)
        yield [*command, destination], env


def probe():
    with session() as (command, env):
        reply = subprocess.run(
            command, env=env, capture_output=True, timeout=30, check=False
        )
        if (
            reply.returncode != 255
            or b"Permission denied (publickey)" not in reply.stderr
        ):
            raise ValueError(
                "check the cloud VPN, TCP route and independently verified host key"
            )
    print("SSH 22 reachable, host key verified. No login requested.")


def bootstrap(code, limit):
    return shlex.join(
        [
            "/usr/bin/python3",
            "-I",
            "-B",
            "-c",
            BOOTSTRAP,
            str(len(code)),
            hashlib.sha256(code).hexdigest(),
            str(limit),
        ]
    )


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--relay":
        sys.exit("Use python -m tools.research_job probe")
    try:
        relay(sys.argv[2])
    except (OSError, ValueError):
        sys.exit("Managed SSH proxy unavailable")
