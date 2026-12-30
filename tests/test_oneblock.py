"""Real HTTP tests against an in-process OneBlock host (no mocks)."""
import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from oneblock.dsl import DSLError, parse_ir  # noqa: E402
from oneblock.server import (OneBlockHost, TokenStore, Workspace,  # noqa: E402
                             make_handler)

ROOT = Path(__file__).resolve().parent.parent
FULL = "full-token-for-tests"
READONLY = "readonly-token-for-tests"
WRITEONLY = "writeonly-token-for-tests"


class HostFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="oneblock-test-"))
        cls.workspace = cls.tmp / "workspace"
        shutil.copytree(ROOT / "example-workspace", cls.workspace)
        tokens = TokenStore([
            {"id": "full", "token": FULL,
             "scopes": ["read", "write", "diff"]},
            {"id": "ro", "token": READONLY, "scopes": ["read"]},
            {"id": "wo", "token": WRITEONLY, "scopes": ["write"]},
        ])
        host = OneBlockHost(Workspace(cls.workspace), tokens)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0),
                                         make_handler(host))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def call(self, action, params=None, token=FULL, echo="t",
             idem=None, url_action=None, headers=None, raw=None):
        body = raw if raw is not None else json.dumps(
            {"action": action, "params": params or {}, "echo": echo,
             **({"idempotency_key": idem} if idem else {})}).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/oneblock/v1/"
            f"{url_action or action}",
            data=body, method="POST",
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {token}"}
                        if token else {}),
                     **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def get_ir(self):
        _, env = self.call("script.get_ir", {"sprite": "Hero"})
        assert env["retcode"] == 0, env
        return env["data"]


class TestAuthAndEnvelope(HostFixture):
    def test_no_token_2001(self):
        _, env = self.call("get_status", token=None)
        self.assertEqual(env["retcode"], 2001)

    def test_bad_token_2001(self):
        _, env = self.call("get_status", token="wrong")
        self.assertEqual(env["retcode"], 2001)

    def test_scope_isolation_read_cannot_write(self):
        _, env = self.call(
            "script.apply_ir",
            {"sprite": "Hero", "ir": "", "base_sha256": "0" * 64},
            token=READONLY)
        self.assertEqual(env["retcode"], 2003)

    def test_scope_orthogonal_write_cannot_read(self):
        # write does not imply read (non-hierarchical scopes)
        _, env = self.call("script.get_ir", {"sprite": "Hero"},
                           token=WRITEONLY)
        self.assertEqual(env["retcode"], 2003)

    def test_rollback_needs_write_and_diff(self):
        _, env = self.call("checkpoint.rollback",
                           {"checkpoint_id": "cp_0001"}, token=WRITEONLY)
        self.assertEqual(env["retcode"], 2003)

    def test_origin_not_allowed_2006(self):
        status, env = self.call(
            "get_status", headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)
        self.assertEqual(env["retcode"], 2006)

    def test_action_mismatch_1003(self):
        _, env = self.call("project.get_meta", url_action="get_status")
        self.assertEqual(env["retcode"], 1003)

    def test_invalid_json_1001_and_envelope_1002(self):
        _, env = self.call("get_status", raw=b"{broken")
        self.assertEqual(env["retcode"], 1001)
        self.assertEqual(env["echo"], "")
        _, env = self.call(
            "get_status",
            raw=json.dumps({"action": "get_status"}).encode())
        self.assertEqual(env["retcode"], 1002)

    def test_echo_type_preserved(self):
        _, env = self.call("get_status", echo=42)
        self.assertEqual(env["echo"], 42)
        self.assertIs(type(env["echo"]), int)
        _, env = self.call("get_status", echo="42")
        self.assertEqual(env["echo"], "42")
        self.assertIs(type(env["echo"]), str)

    def test_unknown_and_unimplemented_action(self):
        _, env = self.call("nope.nope")
        self.assertEqual(env["retcode"], 3001)
        # vm.start needs execute scope; full token lacks it -> 2003 first
        _, env = self.call("vm.start", {"turbo_mode": True})
        self.assertEqual(env["retcode"], 2003)

    def test_capabilities_honest(self):
        _, env = self.call("get_status")
        caps = env["data"]["capabilities"]
        self.assertIn("script.scratch_ir", caps)
        self.assertNotIn("completion.ghost_blocks", caps)
        self.assertNotIn("diff.visual_blocks", caps)


class TestWorkspaceFlow(HostFixture):
    def test_get_meta_and_ir(self):
        _, env = self.call("project.get_meta")
        self.assertEqual(env["retcode"], 0)
        names = [s["name"] for s in env["data"]["sprites"]]
        self.assertEqual(names, ["Hero", "Stage"])
        data = self.get_ir()
        self.assertIn("when_green_flag", data["ir"])
        self.assertEqual(len(data["sha256"]), 64)

    def test_sprite_not_found_3004(self):
        _, env = self.call("script.get_ir", {"sprite": "Nope"})
        self.assertEqual(env["retcode"], 3004)

    def test_path_traversal_2005(self):
        for bad in ("../Hero", "..", "a/b", "a\\b", "/etc/passwd"):
            _, env = self.call("script.get_ir", {"sprite": bad})
            self.assertEqual(env["retcode"], 2005, bad)
        _, env = self.call("checkpoint.rollback",
                           {"checkpoint_id": "../cp_0001"})
        self.assertEqual(env["retcode"], 2005)

    def test_validate_ok_and_syntax_error_line(self):
        data = self.get_ir()
        _, env = self.call("script.validate_ir",
                           {"sprite": "Hero", "ir": data["ir"]})
        self.assertEqual(env["retcode"], 0)
        self.assertTrue(env["data"]["valid"])
        self.assertGreater(env["data"]["blocks_count"], 0)

        bad = ("@event.when_green_flag() {\n"
               "    motion.move_steps(steps=~10)\n"  # missing ;
               "}\n")
        _, env = self.call("script.validate_ir",
                           {"sprite": "Hero", "ir": bad})
        self.assertEqual(env["retcode"], 4001)
        self.assertEqual(env["data"]["line"], 3)

    def test_unknown_opcode_4002_and_extension_4003(self):
        ir = ("@event.when_green_flag() {\n"
              "    unknown_cat.nonexistent_op();\n}\n")
        _, env = self.call("script.validate_ir",
                           {"sprite": "Hero", "ir": ir})
        self.assertEqual(env["retcode"], 4002)
        ir = ("@event.when_green_flag() {\n"
              "    pen.pen_down();\n}\n")
        _, env = self.call("script.validate_ir",
                           {"sprite": "Hero", "ir": ir})
        self.assertEqual(env["retcode"], 4003)

    def test_diff_preview(self):
        data = self.get_ir()
        proposed = data["ir"].replace("steps=~10", "steps=~25")
        _, env = self.call("diff.preview",
                           {"sprite": "Hero", "proposed_ir": proposed})
        self.assertEqual(env["retcode"], 0)
        self.assertEqual(len(env["data"]["added"]), 1)
        self.assertEqual(len(env["data"]["deleted"]), 1)
        self.assertIn("steps=~25", env["data"]["added"][0]["text"])

    def test_optimistic_lock_conflict_5002(self):
        data = self.get_ir()
        _, env = self.call(
            "script.apply_ir",
            {"sprite": "Hero", "ir": data["ir"],
             "base_sha256": "deadbeef" * 8, "create_checkpoint": False})
        self.assertEqual(env["retcode"], 5002)
        self.assertEqual(env["data"]["actual_sha256"], data["sha256"])

    def test_apply_idempotency_and_rollback_cycle(self):
        data = self.get_ir()
        proposed = data["ir"].replace("steps=~10", "steps=~25")
        params = {"sprite": "Hero", "ir": proposed,
                  "base_sha256": data["sha256"],
                  "create_checkpoint": True}
        _, env1 = self.call("script.apply_ir", params,
                            idem="test-apply-0001")
        self.assertEqual(env1["retcode"], 0, env1)
        checkpoint_id = env1["data"]["checkpoint_id"]
        self.assertTrue(checkpoint_id.startswith("cp_"))

        # idempotent replay: same key + same params returns same result
        # even though base_sha256 no longer matches disk
        _, env2 = self.call("script.apply_ir", params,
                            idem="test-apply-0001")
        self.assertEqual(env2["retcode"], 0)
        self.assertEqual(env2["data"]["sha256"], env1["data"]["sha256"])
        self.assertEqual(env2["data"]["checkpoint_id"], checkpoint_id)

        # same key, different params -> 1007
        _, env3 = self.call(
            "script.apply_ir", {**params, "ir": data["ir"]},
            idem="test-apply-0001")
        self.assertEqual(env3["retcode"], 1007)

        after = self.get_ir()
        self.assertIn("steps=~25", after["ir"])

        _, env = self.call("checkpoint.list")
        ids = [c["checkpoint_id"] for c in env["data"]["checkpoints"]]
        self.assertIn(checkpoint_id, ids)

        _, env = self.call("checkpoint.rollback",
                           {"checkpoint_id": checkpoint_id})
        self.assertEqual(env["retcode"], 0, env)
        restored = self.get_ir()
        self.assertEqual(restored["sha256"], data["sha256"])

    def test_checkpoint_not_found_3005(self):
        _, env = self.call("checkpoint.rollback",
                           {"checkpoint_id": "cp_9999"})
        self.assertEqual(env["retcode"], 3005)


class TestDSLParser(unittest.TestCase):
    def test_spec_example(self):
        ir = ('@pos(0, 0)\n@event.when_green_flag() {\n'
              '  var score = 0;\n'
              '  data.set_variable(variable=#VARIABLE:"score", value=~0);\n'
              '  motion.move_steps(steps=~10);\n'
              '  @raw("looks_thinkforsecs", '
              '{"MESSAGE": "ready", "SECS": 1});\n}\n')
        result = parse_ir(ir)
        self.assertEqual(result.scripts, 1)
        self.assertGreaterEqual(result.blocks_count, 4)

    def test_nested_and_reporter(self):
        ir = ('@event.when_green_flag() {\n'
              '  control.forever() {\n'
              '    control.if_else(condition=operator.gt('
              'operand1=sensing.mouse_x(), operand2=~0)) {\n'
              '      motion.change_x_by(dx=~1);\n'
              '    } else {\n'
              '      motion.change_x_by(dx=~-1);\n'
              '    }\n  }\n}\n')
        result = parse_ir(ir)
        self.assertGreater(result.blocks_count, 5)

    def test_bad_pos_4005(self):
        with self.assertRaises(DSLError) as ctx:
            parse_ir('@pos(a, 0)\n@event.when_green_flag() {}\n')
        self.assertEqual(ctx.exception.code, 4005)

    def test_unterminated_block_line(self):
        with self.assertRaises(DSLError) as ctx:
            parse_ir('@event.when_green_flag() {\n'
                     '  motion.move_steps(steps=~10);\n')
        self.assertEqual(ctx.exception.code, 4001)

    def test_raw_invalid_json_rejected(self):
        with self.assertRaises(DSLError):
            parse_ir('@event.when_green_flag() {\n'
                     '  @raw("x", {not json});\n}\n')

    def test_garbage_rejected_not_silently_passed(self):
        with self.assertRaises(DSLError):
            parse_ir('this is not dsl at all ;;;')


if __name__ == "__main__":
    unittest.main()
