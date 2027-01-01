"""Opt-in, offline corpus audit. Do not publish samples, contents or their stdout."""

from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from collections import Counter
import hashlib, json, subprocess, sys, time
from ob.project import from_sb3, to_sb3
from ob.compiler import Report, emit
from tests.test_compile import TARGETS, command


def fingerprint(path):
    with ZipFile(path) as z:
        return json.loads(z.read("project.json")), {
            k: hashlib.sha256(z.read(k)).hexdigest()
            for k in z.namelist()
            if not k.endswith("/") and k != "project.json"
        }


def audit(path):
    result = {"file": path.name, "frames": 3, "targets": {}}
    with TemporaryDirectory(dir=".tmp") as d:
        root = Path(d).resolve()
        src = root / "workspace"
        from_sb3(path, src)
        to_sb3(src, root / "out.sb3")
        before, assets = fingerprint(path)
        after, assets2 = fingerprint(root / "out.sb3")
        result.update(
            json=before == after,
            assets=assets == assets2,
            media=dict(Counter(k.rsplit(".", 1)[-1] for k in assets)),
            monitors=len(before.get("monitors", [])),
            extensions=before.get("extensions", []),
            comments=sum(len(t.get("comments", {})) for t in before["targets"]),
            cloud=sum(
                len(v) > 2 and bool(v[2])
                for t in before["targets"]
                for v in t.get("variables", {}).values()
            ),
            mutations=sum(
                isinstance(b, dict) and "mutation" in b
                for t in before["targets"]
                for b in t["blocks"].values()
            ),
        )
        for lang in TARGETS:
            record = result["targets"][lang] = {}
            try:
                report = Report(lang)
                out = root / lang
                rc = emit(src, out, report)
                record.update(report.result()["summary"])
                if rc:
                    record["blocked"] = True
                    continue
                cmd = command(lang, out)
                r = subprocess.run(
                    [*cmd, "--frames", "3"],
                    cwd=out,
                    input=b"",
                    capture_output=True,
                    timeout=25,
                )
                record.update(
                    exit=r.returncode,
                    stdout_bytes=len(r.stdout),
                    sha256=hashlib.sha256(r.stdout).hexdigest(),
                    warnings_4108=r.stderr.count(b"4108:"),
                    other_stderr_lines=sum(
                        not v.startswith(b"4108:") for v in r.stderr.splitlines()
                    ),
                )
                if record["other_stderr_lines"]:
                    print(
                        lang,
                        r.stderr.splitlines()[-1][:120],
                        file=sys.stderr,
                        flush=True,
                    )
            except Exception as e:
                record["error"] = type(e).__name__
                print(
                    lang, type(e).__name__, str(e)[-160:], file=sys.stderr, flush=True
                )
    return result


if __name__ == "__main__":
    paths = sorted(Path("../fixtures").glob("*.sb3"))
    if not paths:
        sys.exit("No .sb3 files in ../fixtures; not tested")
    with Path("showcase/evidence/fixtures.jsonl").open("w") as log:
        for i, p in enumerate(paths):
            try:
                r = audit(p)
            except Exception as e:
                r = {"file": p.name, "error": type(e).__name__}
            print(json.dumps(r, ensure_ascii=False), file=log, flush=True)
            print(
                i,
                r.get("json"),
                r.get("assets"),
                [t.get("exit", t.get("error")) for t in r.get("targets", {}).values()],
                flush=True,
            )
