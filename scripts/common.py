#!/usr/bin/env python3
"""Shared evidence harness for the ETE.

Every command runs in a real macOS PTY (so colours, tables and progress output look exactly
as they do in a terminal). Each "session" records the raw ANSI stream; a later Playwright
pass renders it through xterm.js into a PNG. Each command's plain output and exit code are
also stored as JSON so the report can quote results without a screenshot.

The point of the harness is the layering the exam asks for: for every object we
  1. show the YAML          (cat <file>)
  2. run the command        (kubectl apply / helm ...)
  3. show the result        (kubectl get / describe / logs / curl)
"""
from __future__ import annotations

import fcntl
import json
import os
import pty
import re
import select
import signal
import struct
import subprocess
import termios
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"

ANSI_ESCAPE_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")


def strip_ansi(text: str) -> str:
    cleaned = ANSI_ESCAPE_RE.sub("", text)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    return cleaned


class PtyRunner:
    """Runs shell commands in a PTY and records the ANSI stream for xterm rendering."""

    def __init__(self, part: str, section_id: str, title: str, marks: int | None = None,
                 prompt_label: str = "ete"):
        self.part = part
        self.section_id = section_id
        self.title = title
        self.marks = marks
        self.prompt_label = prompt_label
        self.raw_chunks: list[bytes] = []
        self.commands: list[dict] = []
        self.out_dir = EVIDENCE / part
        self.pty_dir = self.out_dir / "pty"
        self.log_dir = self.out_dir / "logs"
        self.pty_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def _prompt(self, cmd: str) -> bytes:
        # One-line prompt, mirroring a clean zsh prompt inside the ete project.
        line = (
            f"\x1b[1;32mdan@MacBook-Pro\x1b[0m "
            f"\x1b[1;34m{self.prompt_label}\x1b[0m "
            f"\x1b[1;36m%\x1b[0m \x1b[1;37m{cmd}\x1b[0m\r\n"
        )
        return line.encode("utf-8")

    def run(self, cmd: str, timeout: int = 300, allow_fail: bool = False,
            note: str | None = None) -> tuple[str, int]:
        if note:
            self.raw_chunks.append(f"\x1b[2m# {note}\x1b[0m\r\n".encode("utf-8"))
        self.raw_chunks.append(self._prompt(cmd))

        master_fd, slave_fd = pty.openpty()
        winsize = struct.pack("HHHH", 46, 116, 0, 0)
        fcntl.ioctl(slave_fd, termios.TIOCSWINSZ, winsize)

        env = os.environ.copy()
        env["TERM"] = "xterm-256color"
        env["CLICOLOR"] = "1"
        env["CLICOLOR_FORCE"] = "1"
        env["PAGER"] = "cat"
        env["NO_COLOR"] = ""

        proc = subprocess.Popen(
            ["/bin/zsh", "-c", cmd],
            cwd=str(ROOT),
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            env=env,
            preexec_fn=os.setsid,
            close_fds=True,
        )
        os.close(slave_fd)

        cmd_bytes = bytearray()
        start = time.time()
        while True:
            if time.time() - start > timeout:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
                cmd_bytes.extend(b"\r\n[Command timed out]\r\n")
                break

            rlist, _, _ = select.select([master_fd], [], [], 0.1)
            if master_fd in rlist:
                try:
                    data = os.read(master_fd, 4096)
                    if not data:
                        break
                    cmd_bytes.extend(data)
                except OSError:
                    break
            elif proc.poll() is not None:
                while True:
                    r2, _, _ = select.select([master_fd], [], [], 0.05)
                    if master_fd not in r2:
                        break
                    try:
                        data = os.read(master_fd, 4096)
                        if not data:
                            break
                        cmd_bytes.extend(data)
                    except OSError:
                        break
                break

        os.close(master_fd)
        rc = proc.wait()

        raw_str = bytes(cmd_bytes).decode("utf-8", errors="replace")
        if raw_str and not raw_str.endswith("\n"):
            cmd_bytes.extend(b"\r\n")
        self.raw_chunks.append(bytes(cmd_bytes))

        plain = strip_ansi(raw_str).strip()
        self.commands.append({"command": cmd, "exitCode": rc, "output": plain})
        print(f"[{self.section_id}] ({rc}) $ {cmd.splitlines()[0]}")
        if rc != 0 and not allow_fail:
            raise RuntimeError(f"Command failed in {self.section_id}: {cmd}\n{plain}")
        return plain, rc

    def shot(self, path: str, cmd: str, display: str | None = None,
             timeout: int = 30) -> bool:
        """Capture a browser page via Playwright. Returns True on success.

        capture_browser.mjs expects: <url> <outPath> [displayUrl].
        """
        args = ["node", str(ROOT / "scripts" / "capture_browser.mjs"), cmd, path]
        if display:
            args.append(display)
        res = subprocess.run(args, cwd=str(ROOT), capture_output=True, text=True)
        if res.returncode != 0:
            print(f"[{self.section_id}] browser capture failed for {cmd}: {res.stderr.strip()}")
        return res.returncode == 0

    def shot_auth(self, path: str, url: str, user: str, password: str,
                  display: str | None = None) -> bool:
        """Browser capture with HTTP basic auth (used for the Jenkins UI)."""
        args = ["node", str(ROOT / "scripts" / "capture_browser.mjs"), url, path,
                display or url, user, password]
        res = subprocess.run(args, cwd=str(ROOT), capture_output=True, text=True)
        if res.returncode != 0:
            print(f"[{self.section_id}] auth browser capture failed for {url}: {res.stderr.strip()}")
        return res.returncode == 0

    def save(self) -> dict:
        pty_path = self.pty_dir / f"{self.section_id}.ansi"
        log_path = self.log_dir / f"{self.section_id}.txt"
        raw_bytes = b"".join(self.raw_chunks)
        pty_path.write_bytes(raw_bytes)
        log_path.write_text(strip_ansi(raw_bytes.decode("utf-8", errors="replace")), encoding="utf-8")
        return {
            "id": self.section_id,
            "part": self.part,
            "title": self.title,
            "marks": self.marks,
            "ptyFile": str(pty_path.relative_to(ROOT)),
            "logFile": str(log_path.relative_to(ROOT)),
            "commands": self.commands,
        }


class PortForward:
    """Keeps one kubectl port-forward alive for a series of browser captures."""

    def __init__(self, namespace: str):
        self.namespace = namespace
        self.proc = None

    def start(self, target: str, local_port: int, remote_port: int,
              wait_path: str = "/healthz", wait_http: bool = True):
        self.stop()
        self.proc = subprocess.Popen(
            ["kubectl", "port-forward", target, f"{local_port}:{remote_port}",
             "-n", self.namespace],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if not wait_http:
            time.sleep(2.0)
            return
        deadline = time.time() + 25
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"port-forward {target} exited")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{local_port}{wait_path}", timeout=1.5) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.4)
        raise RuntimeError(f"port-forward {target} not ready on :{local_port}")

    def stop(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None


def write_sessions(part: str, sessions: list[dict]):
    out = EVIDENCE / part / "sessions.json"
    out.write_text(json.dumps(sessions, indent=2), encoding="utf-8")
    print(f"\nWrote {out} ({len(sessions)} sections)")
