#!/usr/bin/env python3
"""End-to-end demo over real HTTP.

Copies example-workspace to a temp dir, starts the server as a subprocess
on a free port with a generated token, then runs:
get_status -> script.get_ir -> script.validate_ir -> diff.preview ->
script.apply_ir (idempotency key) -> script.get_ir (verify) ->
checkpoint.rollback -> script.get_ir (verify restored).
"""
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(base, token, action, params, echo, idem=None):
    body = {"action": action, "params": params, "echo": echo}
    if idem:
        body["idempotency_key"] = idem
    req = urllib.request.Request(
        f"{base}/{action}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {token}"},
        method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def show(label, envelope):
    print(f"\n== {label} ==")
    print(json.dumps(envelope, ensure_ascii=False, indent=2)[:1200])
    assert envelope["retcode"] == 0, f"{label} failed: {envelope}"
    return envelope["data"]


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="oneblock-demo-"))
    workspace = tmp / "workspace"
    shutil.copytree(ROOT / "example-workspace", workspace)
    token = secrets.token_urlsafe(24)
    port = free_port()
    base = f"http://127.0.0.1:{port}/oneblock/v1"
    env = dict(os.environ, ONEBLOCK_TOKEN=token,
               ONEBLOCK_SCOPES="read,write,diff")
    proc = subprocess.Popen(
        [sys.executable, "-m", "oneblock.server",
         "--workspace", str(workspace), "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(50):
            try:
                status = call(base, token, "get_status", {}, echo=1)
                break
            except OSError:
                if proc.poll() is not None:
                    print(proc.stdout.read())
                    return 1
                time.sleep(0.1)
        show("get_status", status)

        got = show("script.get_ir Hero",
                   call(base, token, "script.get_ir",
                        {"sprite": "Hero"}, echo="get-1"))
        orig_ir, orig_sha = got["ir"], got["sha256"]
        print(f"original sha256={orig_sha}")

        proposed = orig_ir.replace("steps=~10", "steps=~25")
        show("script.validate_ir (proposed)",
             call(base, token, "script.validate_ir",
                  {"sprite": "Hero", "ir": proposed}, echo=2))
        diff = show("diff.preview",
                    call(base, token, "diff.preview",
                         {"sprite": "Hero", "proposed_ir": proposed},
                         echo=3))
        print(diff["unified_diff"])

        applied = show("script.apply_ir",
                       call(base, token, "script.apply_ir",
                            {"sprite": "Hero", "ir": proposed,
                             "base_sha256": orig_sha,
                             "create_checkpoint": True},
                            echo=4, idem="demo-apply-0001"))
        checkpoint_id = applied["checkpoint_id"]
        print(f"applied sha256={applied['sha256']} "
              f"checkpoint={checkpoint_id}")

        after = show("script.get_ir after apply",
                     call(base, token, "script.get_ir",
                          {"sprite": "Hero"}, echo=5))
        assert after["sha256"] == applied["sha256"]
        assert "steps=~25" in after["ir"]
        print("verified: new IR is on disk")

        show("checkpoint.rollback",
             call(base, token, "checkpoint.rollback",
                  {"checkpoint_id": checkpoint_id}, echo=6))
        restored = show("script.get_ir after rollback",
                        call(base, token, "script.get_ir",
                             {"sprite": "Hero"}, echo=7))
        assert restored["sha256"] == orig_sha, "rollback sha mismatch"
        print(f"verified: rolled back to original sha256={orig_sha}")
        print("\nDEMO OK")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
