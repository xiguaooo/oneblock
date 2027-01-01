"Lower IR to a flat, resumable stack program shared by all emitters and host."

import base64, io, argparse, re, shutil, struct, tempfile, sys, wave
from pathlib import Path
from .common import Error, atomic, dump, load, require, safe, save
from .project import ASSET, read_project, from_sb3, Decoder, label
from .ir import Node
from .ops import OPS

TARGETS = dict(
    python="python3-pygame",
    cpp="cpp17-raylib-obvalue",
    js="javascript-canvas",
    rust="rust-raylib",
    java="java-swing",
)
SYMBOLS = "UNSUPPORTED_POINTER_OP UNSUPPORTED_CONCURRENCY UNSUPPORTED_REFLECTION PRECISION_LOSS_RISK DEEP_NESTING_LOWERING UNDECLARED_NATIVE_IO EXCEPTION_LOWERED STUB_GENERATED".split()


class Report:

    def __init__(self, target="python", manifest=None, native=False):
        self.target = target
        self.diags = []
        self.manifest = manifest or {}
        self.native = native

    def add(self, t, n, code, msg, decision=None):
        level = decision or (
            "LOWER"
            if code in (4104, 4105, 4107)
            else "STUB" if code == 4108 else "BLOCK"
        )
        self.diags.append(
            dict(
                code=code,
                symbol=(
                    SYMBOLS[code - 4101]
                    if level != "BRIDGE"
                    else "DECLARED_NATIVE_BRIDGE"
                ),
                decision=level,
                sprite=t["name"],
                line=n.line,
                source_construct=n.op,
                message=msg,
            )
        )

    def result(self):
        summary = {
            k: sum((d["decision"].lower() == k for d in self.diags))
            for k in ("block", "lower", "stub", "bridge")
        }
        return dict(
            protocol_version="1.0.0",
            compiler="oneblock-cc",
            target=TARGETS[self.target],
            can_emit_output=not summary["block"],
            summary=summary,
            diagnostics=self.diags,
        )


def media(root, a, sound):
    file = a.get("md5ext") or a["assetId"] + "." + a["dataFormat"]
    require(ASSET.fullmatch(file), 2005, "asset name")
    p = safe(root, "assets", file)
    require(p.is_file(), 3006, file)
    path = "assets/" + file
    if sound:
        duration = a.get("sampleCount", 0) / max(1, a.get("rate", 1))
        if not duration and file.endswith(".wav"):
            with wave.open(str(p)) as w:
                duration = w.getnframes() / w.getframerate()
        return [a["name"], path, duration]
    from .raster import decode

    w, h, pixels = decode(p, p.stat().st_mtime_ns)
    r = max(1, a.get("bitmapResolution", 1))
    return [
        a["name"],
        path,
        w / r,
        h / r,
        "#000000",
        w,
        h,
        a.get("rotationCenterX", w / 2),
        a.get("rotationCenterY", h / 2),
        r,
        pixels,
    ]


class Builder:

    def __init__(self, t, report):
        self.t = t
        self.r = report
        self.code = []
        self.hats = []
        self.params = {}
        self.defs = {}
        self.decoder = Decoder(t)
        self.seen = set()

    def emit(self, op, x=0):
        self.code.append([op, x])
        return len(self.code) - 1

    def patch(self, i):
        self.code[i][1] = len(self.code)

    def warn(self, n, code, msg, decision=None):
        self.r.add(self.t, n, code, msg, decision)

    def resolve(self, n, expr):
        raw = n.raw
        op = n.op
        rule = self.r.manifest.get(op, {})
        if isinstance(rule, str):
            rule = {"map": rule}
        lower = op.lower()
        requested = rule.get("kind", "")
        for code, pattern, tag in [
            (4101, "(^|_)(pointer|ptr|malloc|free|dereference)", "pointer"),
            (4102, "(^|_)(thread|mutex|atomic|spawnthread)", "thread"),
            (4103, "(^|_)(eval|reflection|exec|dynamiccode)", "reflection"),
        ]:
            if requested == tag or re.search(pattern, lower):
                self.warn(n, code, "Unsafe construct: " + op)
                return
        if requested == "native" or re.match(
            "^(native|file|fs|network|serial|io|gpio|socket|http)_", lower
        ):
            if self.r.native and rule.get("bridge") == "stdout" and (not expr):
                self.warn(n, 4106, "Explicit stdout bridge", "BRIDGE")
                self.emit("push", dump(raw))
                self.emit("bridge")
            else:
                self.warn(
                    n, 4106, "Explicit native capability and bridge contract required"
                )
            return
        if (
            not expr
            and requested == "try_status"
            and ("status" in raw)
            and isinstance(rule.get("flag"), str)
        ):
            self.warn(n, 4107, "Converted status to error flag")
            self.emit("push", rule["flag"])
            self.emit("push", bool(raw["status"]))
            self.emit("data_setvariableto", 2)
            return
        dest = rule.get("map", op)
        if (
            dest in OPS
            and OPS[dest].kind == ("expr" if expr else "cmd")
            and (not raw.get("topLevel"))
        ):
            spec = OPS[dest]
            args = []
            for slot in spec.slots:
                key = rule.get("slots", {}).get(slot, slot.lstrip("@"))
                if key in raw:
                    args.append(raw[key])
                elif key in raw.get("fields", {}):
                    args.append(raw["fields"][key][0])
                elif key in raw.get("inputs", {}):
                    args.append(self.decoder.value(raw["inputs"][key][1]))
                else:
                    raise Error(4004, "missing raw slot " + key)
            self.simple(Node(dest, args, line=n.line))
            return
        self.warn(
            n, 4108, "No executable mapping; explicit diagnostic instruction retained"
        )
        self.emit("unsupported", op)
        if expr:
            self.emit("push", "")
        # Diagnose children hidden behind an unsupported extension hat.
        self.unmapped_children(raw, n.line, include_next=bool(raw.get("topLevel")))

    def unmapped_children(self, b, line, include_next=True):
        links = ([b.get("next")] if include_next else []) + [
            p[1] for p in b.get("inputs", {}).values() if len(p) > 1
        ]
        for bid in links:
            if not isinstance(bid, str) or bid in self.seen:
                continue
            self.seen.add(bid)
            child = self.t.get("blocks", {}).get(bid)
            if isinstance(child, dict):
                n = Node(child["opcode"], raw=child, line=line)
                if n.op not in OPS:
                    self.resolve(n, False)
                else:
                    self.warn(n, 4108, "Unreachable child of unsupported stack")
                    self.unmapped_children(child, line)

    def value(self, v, depth=0):
        if not isinstance(v, Node):
            if isinstance(v, (float, int)) and abs(v) > 2**53 - 1:
                self.warn(self.current, 4104, "Rounded to binary64")
                v = float(v)
            require(type(v) in (str, bool, int, float), 4004, "scalar expected")
            self.emit("push", float(v) if type(v) == int else v)
            return
        if depth == 6:
            self.warn(v, 4105, "Nested expression split into operand stack temporaries")
        if v.raw is not None:
            self.resolve(v, True)
        elif v.op == "id":
            (
                self.emit("arg", self.params[v.a[0]])
                if v.a[0] in self.params
                else self.emit("get", v.a[0])
            )
        elif v.op == "ref":
            self.emit({"VARIABLE": "get", "LIST": "list"}.get(v.a[0], "push"), v.a[1])
        else:
            self.simple(v, depth + 1)

    def simple(self, n, depth=0):
        for slot, v in zip(OPS[n.op].slots, n.a):
            if slot.startswith("@"):
                self.emit("push", label(v))
            else:
                self.value(v, depth)
        self.emit(n.op, len(n.a))

    def body(self, nodes, depth=0):
        for n in nodes:
            self.current = n
            op = n.op
            start = len(self.code)
            if depth == 6:
                self.warn(n, 4105, "Nested flow flattened to branch offsets")
            if n.raw is not None:
                self.resolve(n, False)
            elif op == "var":
                self.emit("push", n.a[0])
                self.value(n.a[1])
                self.emit("data_setvariableto", 2)
            elif op == "call":
                for v in n.a[1:]:
                    self.value(v)
                self.emit("call", n.a[0])
            elif op.startswith("control_if"):
                self.value(n.a[0])
                i = self.emit("jf")
                self.body(n.body, depth + 1)
                j = self.emit("jump")
                self.patch(i)
                self.body(n.alt, depth + 1)
                self.patch(j)
            elif op == "control_repeat":
                self.value(n.a[0])
                i = self.emit("repeat")
                self.body(n.body, depth + 1)
                self.emit("next", i + 1)
                self.patch(i)
            elif op in (
                "control_forever",
                "control_repeat_until",
                "control_wait_until",
            ):
                if n.a:
                    self.value(n.a[0])
                    i = self.emit("jt")
                self.body(n.body, depth + 1)
                self.emit("yield")
                self.emit("jump", start)
                if n.a:
                    self.patch(i)
            else:
                self.simple(n)

    def build(self, nodes):
        for n in nodes:
            self.current = n
            self.params = {}
            if n.raw is not None:
                self.resolve(n, False)
                continue
            if n.op == "def":
                name, args, warp = n.a
                self.params = {k: i for i, k in enumerate(args)}
                self.defs[name] = [len(self.code), len(args), warp]
            else:
                op = n.op
                if op == "event_whenthisspriteclicked" and self.t["isStage"]:
                    op = "event_whenstageclicked"
                value = label(n.a[0]) if n.a else ""
                threshold = -1
                if op == "event_whengreaterthan":
                    threshold = len(self.code)
                    self.value(n.a[1])
                    self.emit("threshold")
                self.hats.append([op, value, len(self.code), threshold])
            self.body(n.body)
            self.emit("return")
        return (self.code, self.hats, self.defs)


def program(root, report, override=None):
    m, ts = read_project(root, override)
    out = []
    for t, ns in ts:
        code, hats, defs = Builder(t, report).build(ns)
        config = [
            t.get(k, default)
            for k, default in zip(
                "name isStage x y direction size volume visible layerOrder rotationStyle currentCostume draggable".split(),
                ["", False, 0, 0, 90, 100, 100, True, 0, "all around", 0, False],
            )
        ]

        def values(k):
            return {v[0]: v[1] for v in t.get(k, {}).values()}

        watches = [
            w.get("params", {}).get("VARIABLE") or w.get("params", {}).get("LIST")
            for w in m.get("monitors", [])
            if w.get("visible")
            and (
                w.get("spriteName") == t["name"]
                or (not w.get("spriteName") and t["isStage"])
            )
        ]
        out.append(
            dict(
                config=config,
                code=code,
                hats=hats,
                defs=defs,
                variables=values("variables"),
                lists=values("lists"),
                costumes=[media(root, c, False) for c in t.get("costumes", [])],
                sounds=[media(root, c, True) for c in t.get("sounds", [])],
                watches=[w for w in watches if w],
                tempo=t.get("tempo", 60),
            )
        )
    return sorted(out, key=lambda t: not t["config"][1])


# Length-prefixed UTF-8 and tagged OBValue rows. Streaming avoids the JVM
# method-size limit and enormous C++ initializer lists in large .sb3 files.
def binary(prog):
    buf = io.BytesIO()

    def count(n):
        buf.write(struct.pack(">I", n))

    def string(s):
        data = s.encode("utf-8")
        count(len(data))
        buf.write(data)

    def value(x):
        if isinstance(x, str):
            buf.write(b"s")
            string(x)
        elif isinstance(x, bool):
            buf.write(b"t" if x else b"f")
        else:
            buf.write(b"n" + struct.pack(">d", float(x or 0)))

    def row(xs):
        count(len(xs))
        for x in xs:
            value(x)

    count(len(prog))
    for t in prog:
        row(t["config"])
        for key in ("code", "hats", "costumes", "sounds"):
            count(len(t[key]))
            for xs in t[key]:
                row(xs)
        for key in ("defs", "lists", "variables"):
            count(len(t[key]))
            for k, v in t[key].items():
                string(k)
                (value if key == "variables" else row)(v)
        row(t["watches"])
        value(t["tempo"])
    return buf.getvalue()


def emit(root, out, report):
    prog = program(root, report)
    result = report.result()
    out.mkdir(parents=True, exist_ok=True)
    save(out / "lowering-report.json", result)
    if not result["can_emit_output"]:
        return 2
    here = Path(__file__).parent
    templates = here / "targets"
    files = {}
    for t in prog:
        for skin in t["costumes"]:
            files[skin[1] + ".rgba"] = skin.pop()
        for _, path, *_ in t["sounds"]:
            files[path] = safe(root, path).read_bytes()
    lang = report.target
    if lang == "js":
        encoded = {k: base64.b64encode(v).decode() for k, v in files.items()}
        (out / "program.js").write_text(
            "const PROGRAM = JSON.parse("
            + dump(dump(prog))
            + ");\nconst FILES = "
            + dump(encoded)
            + ";\n"
        )
        for f in ("index.html", "runtime.js"):
            shutil.copyfile(templates / f, out / f)
        (out / "main.js").write_text(
            'require("./runtime.js").run(' + dump(prog) + ", process.argv.slice(2));\n"
        )
    for path, data in files.items():
        if lang != "js" or path.endswith(".rgba"):
            atomic(safe(out, path), data)
    if lang == "python":
        shutil.copyfile(here / "runtime.py", out / "runtime.py")
        save(out / "program.json", prog)
        (out / "main.py").write_text("""import sys
from pathlib import Path
# Optional project-local pygame installation in the development workspace.
local = Path(__file__).resolve().parent / 'vendor'
if local.is_dir():
    sys.path.insert(0, str(local))
from runtime import main
main()
""")
        (out / "requirements.txt").write_text("pygame==2.6.1\n")
    elif lang != "js":
        atomic(out / "program.ob", binary(prog))
        if lang == "java":
            shutil.copyfile(templates / "Main.java", out / "Main.java")
        else:
            shutil.copyfile(here / "ob_runtime.hpp", out / "ob_runtime.hpp")
            for f in ("loader.hpp", "pixels.hpp"):
                shutil.copyfile(templates / f, out / f)
            if lang == "cpp":
                for f in ("Makefile", "main.cpp"):
                    shutil.copyfile(templates / f, out / f)
            else:
                shutil.copytree(templates / "rust", out, dirs_exist_ok=True)
    return 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("-o", "--output", required=True, type=Path)
    p.add_argument("-t", "--target", choices=TARGETS, required=True)
    p.add_argument("--manifest", type=Path)
    p.add_argument(
        "--native",
        action="store_true",
        help="explicitly authorize manifest stdout bridge",
    )
    a = p.parse_args()
    report = Report(a.target, load(a.manifest) if a.manifest else {}, a.native)
    with tempfile.TemporaryDirectory(
        dir=a.output.resolve().parent if a.output.parent.exists() else Path.cwd()
    ) as tmp:
        src = a.source
        if src.is_file():
            src = Path(tmp)
            from_sb3(a.source, src)
        return emit(src, a.output, report)


if __name__ == "__main__":
    sys.exit(main())
