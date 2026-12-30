"""OneBlock Protocol v1.0.0 minimal reference host (HTTP only).

Standard library only. Implements the envelope, Bearer-token auth with the
five orthogonal scopes, Origin whitelist, idempotency cache, optimistic
locking, checkpoints and the actions listed in IMPLEMENTED_ACTIONS.
Everything else in the 24-action spec returns an explicit not-implemented
error and is NOT advertised in capabilities. No WebSocket, no VM.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .dsl import DSLError, parse_ir

PROTOCOL_VERSION = "1.0.0"
IMPLEMENTATION = {"name": "oneblock-reference", "version": "0.1.0",
                  "mode": "desktop"}
# Honest capability list: diff is line-level (not visual blocks), there is
# no completion channel, so diff.visual_blocks / completion.ghost_blocks
# are deliberately not declared.
CAPABILITIES = ["project.git_layout", "script.scratch_ir",
                "checkpoint.rollback"]

ALL_SCOPES = {"read", "write", "execute", "diff", "native"}

# action -> required scopes (from spec/actions.md + authentication.md)
ACTION_SCOPES = {
    "get_status": {"read"},
    "get_version": {"read"},
    "event.subscribe": {"read"},
    "project.get_meta": {"read"},
    "project.open": {"write"},
    "project.export_sb3": {"write"},
    "project.get_tree": {"read"},
    "sprite.list": {"read"},
    "sprite.create": {"write"},
    "sprite.delete": {"write"},
    "asset.list": {"read"},
    "script.get_ir": {"read"},
    "script.validate_ir": {"read"},
    "script.apply_ir": {"write"},
    "diff.preview": {"diff"},
    "checkpoint.create": {"write"},
    "checkpoint.list": {"read"},
    "checkpoint.rollback": {"write", "diff"},
    "vm.start": {"execute"},
    "vm.stop": {"execute"},
    "vm.broadcast": {"execute"},
    "vm.get_variables": {"read"},
    "vm.get_state": {"read"},
    "completion.suggest_ghost": {"diff"},
}

IMPLEMENTED_ACTIONS = {
    "get_status", "get_version", "project.get_meta", "script.get_ir",
    "script.validate_ir", "script.apply_ir", "diff.preview",
    "checkpoint.create", "checkpoint.list", "checkpoint.rollback",
}

MAX_BODY = 16 * 1024 * 1024
SPRITE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]*$")
CHECKPOINT_ID_RE = re.compile(r"^cp_\d{4,}$")


class ApiError(Exception):
    def __init__(self, retcode: int, message: str, data=None):
        super().__init__(message)
        self.retcode = retcode
        self.message = message
        self.data = data


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class TokenStore:
    """Tokens from config file or environment.

    Config file format:
      {"tokens": [{"id": "dev", "token": "...", "scopes": ["read", ...]}],
       "allowed_origins": ["http://localhost:3000"]}
    Env shortcut: ONEBLOCK_TOKEN + ONEBLOCK_SCOPES="read,write,diff".
    """

    def __init__(self, tokens: list[dict], allowed_origins=()):
        self.entries = []
        for t in tokens:
            scopes = set(t.get("scopes", []))
            unknown = scopes - ALL_SCOPES
            if unknown:
                raise ValueError(f"unknown scopes: {sorted(unknown)}")
            self.entries.append({
                "id": t.get("id", "token"),
                "digest": hashlib.sha256(
                    t["token"].encode("utf-8")).hexdigest(),
                "scopes": scopes,
            })
        self.allowed_origins = list(allowed_origins)

    @classmethod
    def load(cls, config_path: str | None) -> "TokenStore":
        if config_path:
            cfg = json.loads(Path(config_path).read_text("utf-8"))
            return cls(cfg.get("tokens", []),
                       cfg.get("allowed_origins", []))
        env_json = os.environ.get("ONEBLOCK_TOKENS_JSON")
        if env_json:
            cfg = json.loads(env_json)
            if isinstance(cfg, list):
                cfg = {"tokens": cfg}
            return cls(cfg.get("tokens", []),
                       cfg.get("allowed_origins", []))
        token = os.environ.get("ONEBLOCK_TOKEN")
        if token:
            scopes = [s.strip() for s in
                      os.environ.get("ONEBLOCK_SCOPES",
                                     "read,write,diff").split(",")
                      if s.strip()]
            origins = [o.strip() for o in
                       os.environ.get("ONEBLOCK_ALLOWED_ORIGINS",
                                      "").split(",") if o.strip()]
            return cls([{"id": "env", "token": token, "scopes": scopes}],
                       origins)
        raise SystemExit(
            "no tokens configured: pass --tokens FILE or set "
            "ONEBLOCK_TOKEN (see README)")

    def authenticate(self, header: str | None) -> dict:
        if not header or not header.startswith("Bearer "):
            raise ApiError(2001, "missing Bearer token")
        presented = hashlib.sha256(
            header[len("Bearer "):].encode("utf-8")).hexdigest()
        for entry in self.entries:
            if hmac.compare_digest(presented, entry["digest"]):
                return entry
        raise ApiError(2001, "invalid Bearer token")


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()
        if not (self.root / "project.json").is_file():
            raise SystemExit(
                f"workspace {self.root} has no project.json; "
                "point --workspace at a OneBlock workspace")
        self.write_lock = threading.Lock()

    # -- paths ---------------------------------------------------------
    def sprite_dir(self, name) -> Path:
        if (not isinstance(name, str) or not name
                or ".." in name or "/" in name or "\\" in name
                or "\x00" in name
                or any(ord(c) < 32 for c in name)
                or not SPRITE_NAME_RE.match(name)):
            raise ApiError(2005, f"path traversal denied for sprite "
                                  f"name {name!r}")
        path = (self.root / "sprites" / name).resolve()
        sprites_root = (self.root / "sprites").resolve()
        if sprites_root not in path.parents and path != sprites_root:
            raise ApiError(2005, "path traversal denied (symlink escape)")
        return path

    def ir_path(self, name) -> Path:
        return self.sprite_dir(name) / "code.scratchdsl"

    def read_ir(self, name) -> tuple[str, str]:
        path = self.ir_path(name)
        if not path.is_file():
            raise ApiError(3004, f"sprite {name!r} not found")
        text = path.read_text("utf-8")
        return text, sha256_text(text)

    def project_meta(self) -> dict:
        meta = json.loads((self.root / "project.json").read_text("utf-8"))
        sprites = []
        sprites_dir = self.root / "sprites"
        if sprites_dir.is_dir():
            for child in sorted(sprites_dir.iterdir()):
                if child.is_dir():
                    ir = child / "code.scratchdsl"
                    sprites.append({
                        "name": child.name,
                        "is_stage": child.name == "Stage",
                        "sha256": (sha256_bytes(ir.read_bytes())
                                   if ir.is_file() else None),
                    })
        return {
            "schema_version": meta.get("schema_version", "1.0.0"),
            "name": meta.get("name", self.root.name),
            "root_path": str(self.root),
            "tree_sha256": self.tree_sha256(),
            "sprites": sprites,
            "extensions": meta.get("extensions", []),
        }

    def tree_manifest(self) -> list[tuple[str, str]]:
        entries = []
        for base in ("project.json", "sprites", "assets"):
            p = self.root / base
            if p.is_file():
                entries.append((base, sha256_bytes(p.read_bytes())))
            elif p.is_dir():
                for f in sorted(p.rglob("*")):
                    if f.is_file():
                        entries.append((
                            str(f.relative_to(self.root)),
                            sha256_bytes(f.read_bytes())))
        return entries

    def tree_sha256(self) -> str:
        h = hashlib.sha256()
        for rel, digest in self.tree_manifest():
            h.update(f"{rel}\0{digest}\n".encode("utf-8"))
        return h.hexdigest()

    # -- checkpoints ---------------------------------------------------
    def checkpoints_dir(self) -> Path:
        d = self.root / ".oneblock" / "checkpoints"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def list_checkpoints(self) -> list[dict]:
        out = []
        d = self.root / ".oneblock" / "checkpoints"
        if d.is_dir():
            for meta_file in sorted(d.glob("cp_*.json")):
                try:
                    out.append(json.loads(meta_file.read_text("utf-8")))
                except (ValueError, OSError):
                    continue
        return out

    def create_checkpoint(self, label: str | None = None) -> dict:
        existing = self.list_checkpoints()
        nums = [int(c["checkpoint_id"][3:]) for c in existing
                if CHECKPOINT_ID_RE.match(c.get("checkpoint_id", ""))]
        cid = f"cp_{max(nums, default=0) + 1:04d}"
        dest = self.checkpoints_dir() / cid
        try:
            dest.mkdir(parents=True)
            shutil.copy2(self.root / "project.json",
                         dest / "project.json")
            for base in ("sprites", "assets"):
                src = self.root / base
                if src.is_dir():
                    shutil.copytree(src, dest / base)
                else:
                    (dest / base).mkdir()
        except OSError as e:
            shutil.rmtree(dest, ignore_errors=True)
            raise ApiError(5004, f"checkpoint failed: {e}")
        meta = {
            "checkpoint_id": cid,
            "created_at": datetime.now(timezone.utc)
                            .strftime("%Y-%m-%dT%H:%M:%SZ"),
            "label": label,
            "tree_sha256": self.tree_sha256(),
        }
        (self.checkpoints_dir() / f"{cid}.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", "utf-8")
        return meta

    def rollback(self, checkpoint_id) -> dict:
        if (not isinstance(checkpoint_id, str)
                or not CHECKPOINT_ID_RE.match(checkpoint_id)):
            raise ApiError(2005, "path traversal denied for "
                                  "checkpoint_id")
        src = self.checkpoints_dir() / checkpoint_id
        if not src.is_dir():
            raise ApiError(3005, f"checkpoint {checkpoint_id!r} not found")
        # Stage current state so a failed restore can be undone.
        staging = self.root / ".oneblock" / f".rollback-staging-{os.getpid()}"
        try:
            if staging.exists():
                shutil.rmtree(staging)
            staging.mkdir(parents=True)
            shutil.copy2(self.root / "project.json",
                         staging / "project.json")
            for base in ("sprites", "assets"):
                if (self.root / base).is_dir():
                    shutil.copytree(self.root / base, staging / base)
            try:
                shutil.copy2(src / "project.json",
                             self.root / "project.json")
                for base in ("sprites", "assets"):
                    if (self.root / base).exists():
                        shutil.rmtree(self.root / base)
                    shutil.copytree(src / base, self.root / base)
            except OSError as e:
                # restore staging
                try:
                    shutil.copy2(staging / "project.json",
                                 self.root / "project.json")
                    for base in ("sprites", "assets"):
                        if (self.root / base).exists():
                            shutil.rmtree(self.root / base)
                        if (staging / base).is_dir():
                            shutil.copytree(staging / base,
                                            self.root / base)
                except OSError:
                    raise ApiError(5005, "atomic rollback failed; "
                                         "workspace needs manual repair")
                raise ApiError(5003, f"rollback IO error: {e}")
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return {"checkpoint_id": checkpoint_id,
                "tree_sha256": self.tree_sha256()}


class OneBlockHost:
    def __init__(self, workspace: Workspace, tokens: TokenStore):
        self.ws = workspace
        self.tokens = tokens
        self.idempotency: dict[tuple, dict] = {}
        self.idem_lock = threading.Lock()

    # -- dispatch ------------------------------------------------------
    def handle(self, url_action: str, body: bytes,
               auth_header: str | None, origin: str | None):
        """Returns (http_status, envelope_dict)."""
        echo = ""
        try:
            if origin is not None and \
                    origin not in self.tokens.allowed_origins:
                raise ApiError(2006, f"origin {origin!r} not allowed")
            if len(body) > MAX_BODY:
                raise ApiError(1005, "payload too large (16 MiB limit)")
            try:
                req = json.loads(body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise ApiError(1001, "request body is not valid UTF-8 JSON")
            if not isinstance(req, dict):
                raise ApiError(1002, "envelope must be a JSON object")
            echo = req.get("echo", "")
            action = req.get("action")
            params = req.get("params")
            if (not isinstance(action, str) or not isinstance(params, dict)
                    or "echo" not in req
                    or not isinstance(req["echo"], (str, int))
                    or isinstance(req["echo"], bool)):
                raise ApiError(1002, "envelope requires action (string), "
                                     "params (object), echo (string|int)")
            if action != url_action:
                raise ApiError(1003, "URL action does not match body action")
            if action not in ACTION_SCOPES:
                raise ApiError(3001, f"unknown action {action!r}")
            token = self.tokens.authenticate(auth_header)
            required = ACTION_SCOPES[action]
            if not required.issubset(token["scopes"]):
                raise ApiError(
                    2003,
                    f"action {action} requires scope(s) "
                    f"{sorted(required)}, token has "
                    f"{sorted(token['scopes'])}")
            if action not in IMPLEMENTED_ACTIONS:
                raise ApiError(
                    3001,
                    f"action {action} is defined by the spec but not "
                    "implemented by this host (capability not declared)",
                    data={"action": action, "implemented": False,
                          "capabilities": CAPABILITIES})
            idem_key = req.get("idempotency_key")
            if idem_key is not None:
                if not isinstance(idem_key, str) or \
                        not (8 <= len(idem_key) <= 128):
                    raise ApiError(3002, "idempotency_key must be "
                                         "8-128 chars")
                return 200, self._idempotent(
                    token, action, params, echo, idem_key)
            data = self.dispatch(action, params)
            return 200, self._ok(data, echo)
        except ApiError as e:
            status = 403 if e.retcode == 2006 else 200
            return status, {"status": "failed", "retcode": e.retcode,
                            "data": e.data, "message": e.message,
                            "echo": echo}
        except Exception as e:  # noqa: BLE001 - envelope must not leak stack
            return 200, {"status": "failed", "retcode": 6004,
                         "data": None, "message": f"internal error: {e}",
                         "echo": echo}

    def _ok(self, data, echo):
        return {"status": "ok", "retcode": 0, "data": data,
                "message": "ok", "echo": echo}

    def _idempotent(self, token, action, params, echo, key):
        params_digest = sha256_text(json.dumps(
            params, sort_keys=True, ensure_ascii=False))
        cache_key = (token["id"], key)
        now = time.monotonic()
        with self.idem_lock:
            hit = self.idempotency.get(cache_key)
            if hit and now - hit["time"] < 300:
                if hit["action"] != action or \
                        hit["params_digest"] != params_digest:
                    raise ApiError(
                        1007, "idempotency_key reused with different "
                              "action/params")
                replay = dict(hit["envelope"])
                replay["echo"] = echo
                return replay
        data = self.dispatch(action, params)
        envelope = self._ok(data, echo)
        with self.idem_lock:
            self.idempotency[cache_key] = {
                "time": now, "action": action,
                "params_digest": params_digest, "envelope": envelope}
        return envelope

    # -- actions -------------------------------------------------------
    def dispatch(self, action: str, params: dict):
        handler = getattr(self, "act_" + action.replace(".", "_"))
        return handler(params)

    def _require(self, params, *names):
        for name in names:
            if name not in params:
                raise ApiError(3002, f"missing param {name!r}")

    def act_get_status(self, params):
        meta = self.ws.project_meta()
        return {"ready": True, "project_open": True, "vm_running": False,
                "locked": self.ws.write_lock.locked(),
                "active_project": meta["name"],
                "capabilities": CAPABILITIES,
                "implementation": IMPLEMENTATION,
                "implemented_actions": sorted(IMPLEMENTED_ACTIONS)}

    def act_get_version(self, params):
        return {"protocol_version": PROTOCOL_VERSION,
                "implementation": IMPLEMENTATION,
                "capabilities": CAPABILITIES}

    def act_project_get_meta(self, params):
        return self.ws.project_meta()

    def act_script_get_ir(self, params):
        self._require(params, "sprite")
        text, digest = self.ws.read_ir(params["sprite"])
        return {"sprite": params["sprite"], "ir": text, "sha256": digest}

    def _validate(self, ir):
        extensions = self.ws.project_meta().get("extensions", [])
        try:
            return parse_ir(ir, declared_extensions=extensions)
        except DSLError as e:
            raise ApiError(e.code, e.message,
                           data={"line": e.line, "col": e.col})

    def act_script_validate_ir(self, params):
        self._require(params, "sprite", "ir")
        self.ws.sprite_dir(params["sprite"])  # traversal check
        result = self._validate(params["ir"])
        return {"valid": True, "blocks_count": result.blocks_count,
                "scripts": result.scripts, "warnings": result.warnings}

    def act_diff_preview(self, params):
        self._require(params, "sprite", "proposed_ir")
        current, digest = self.ws.read_ir(params["sprite"])
        self._validate(params["proposed_ir"])
        diff_lines = list(difflib.unified_diff(
            current.splitlines(), params["proposed_ir"].splitlines(),
            fromfile=f"sprites/{params['sprite']}/code.scratchdsl",
            tofile="proposed", lineterm=""))
        added, deleted = [], []
        for line in diff_lines:
            if line.startswith("+") and not line.startswith("+++"):
                added.append({"text": line[1:]})
            elif line.startswith("-") and not line.startswith("---"):
                deleted.append({"text": line[1:]})
        checkpoints = self.ws.list_checkpoints()
        return {
            "sprite": params["sprite"],
            "base_sha256": digest,
            "base_checkpoint": (checkpoints[-1]["checkpoint_id"]
                                if checkpoints else None),
            "added": added, "deleted": deleted, "modified": [],
            "unified_diff": "\n".join(diff_lines),
        }

    def act_script_apply_ir(self, params):
        self._require(params, "sprite", "ir", "base_sha256")
        if not self.ws.write_lock.acquire(blocking=False):
            raise ApiError(5001, "workspace write lock held")
        try:
            path = self.ws.ir_path(params["sprite"])
            if not path.is_file():
                raise ApiError(3004, f"sprite {params['sprite']!r} "
                                     "not found")
            current = path.read_text("utf-8")
            actual = sha256_text(current)
            if params["base_sha256"] != actual:
                raise ApiError(
                    5002, "base_sha256 does not match current "
                          f"sprites/{params['sprite']}/code.scratchdsl",
                    data={"sprite": params["sprite"],
                          "expected_sha256": params["base_sha256"],
                          "actual_sha256": actual})
            self._validate(params["ir"])
            checkpoint_id = None
            if params.get("create_checkpoint", True):
                checkpoint_id = self.ws.create_checkpoint(
                    label=f"before apply_ir {params['sprite']}"
                )["checkpoint_id"]
            tmp = path.with_suffix(".scratchdsl.tmp")
            tmp.write_text(params["ir"], "utf-8", newline="\n")
            os.replace(tmp, path)  # atomic on same filesystem
            return {"sprite": params["sprite"],
                    "sha256": sha256_text(params["ir"]),
                    "checkpoint_id": checkpoint_id}
        finally:
            self.ws.write_lock.release()

    def act_checkpoint_create(self, params):
        if not self.ws.write_lock.acquire(blocking=False):
            raise ApiError(5001, "workspace write lock held")
        try:
            return self.ws.create_checkpoint(params.get("label"))
        finally:
            self.ws.write_lock.release()

    def act_checkpoint_list(self, params):
        return {"checkpoints": self.ws.list_checkpoints()}

    def act_checkpoint_rollback(self, params):
        self._require(params, "checkpoint_id")
        if not self.ws.write_lock.acquire(blocking=False):
            raise ApiError(5001, "workspace write lock held")
        try:
            return self.ws.rollback(params["checkpoint_id"])
        finally:
            self.ws.write_lock.release()


def make_handler(host: OneBlockHost):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # keep stdout clean, no tokens
            sys.stderr.write("%s %s\n" % (self.command, self.path))

        def _send_json(self, status: int, obj: dict):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            origin = self.headers.get("Origin")
            if origin is not None and \
                    origin not in host.tokens.allowed_origins:
                self._send_json(403, {"status": "failed", "retcode": 2006,
                                      "data": None,
                                      "message": "origin not allowed",
                                      "echo": ""})
                return
            self.send_response(204)
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers",
                             "Authorization, Content-Type, "
                             "X-OneBlock-Self-ID, X-File-Ext")
            self.send_header("Access-Control-Allow-Methods",
                             "GET, POST, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            prefix = "/oneblock/v1/"
            if not self.path.startswith(prefix):
                self._send_json(404, {"status": "failed", "retcode": 1004,
                                      "data": None,
                                      "message": "unsupported path/version",
                                      "echo": ""})
                return
            action = self.path[len(prefix):]
            if "/" in action or "%" in action:
                self._send_json(200, {"status": "failed", "retcode": 3001,
                                      "data": None,
                                      "message": "unknown action",
                                      "echo": ""})
                return
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            status, envelope = host.handle(
                action, body, self.headers.get("Authorization"),
                self.headers.get("Origin"))
            self._send_json(status, envelope)

        def do_GET(self):
            # Asset download / WS upgrade are not implemented in this host.
            self._send_json(200, {
                "status": "failed", "retcode": 3001, "data": None,
                "message": "GET endpoints (assets, websocket) are not "
                           "implemented by this host", "echo": ""})

    return Handler


def serve(workspace: str, tokens: TokenStore, host_addr: str, port: int):
    ws = Workspace(Path(workspace))
    host = OneBlockHost(ws, tokens)
    server = ThreadingHTTPServer((host_addr, port), make_handler(host))
    print(f"oneblock-reference listening on http://{host_addr}:"
          f"{server.server_address[1]}/oneblock/v1 "
          f"(workspace={ws.root})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="oneblock-reference")
    parser.add_argument("--workspace", default="example-workspace")
    parser.add_argument("--tokens", default=None,
                        help="JSON token config file")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--gen-token", action="store_true",
                        help="print a random token and exit")
    args = parser.parse_args(argv)
    if args.gen_token:
        print(secrets.token_urlsafe(32))
        return 0
    tokens = TokenStore.load(args.tokens)
    serve(args.workspace, tokens, args.host, args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
