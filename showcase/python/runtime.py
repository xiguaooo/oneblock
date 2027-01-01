"Standalone 30 Hz bytecode VM. No compiler dependency in generated projects."

import argparse, array, copy, datetime, json, math, os, sys, time
from pathlib import Path
from types import SimpleNamespace as NS

PI = math.pi


def text(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        if not math.isfinite(v):
            return "NaN" if math.isnan(v) else ("-" if v < 0 else "") + "Infinity"
        if not v:
            return "0"
        raw = repr(float(v))
        if 1e-06 <= abs(v) < 1e21:
            if "e" in raw:
                from decimal import Decimal

                return format(Decimal(raw), "f")
            return raw.removesuffix(".0")
        return raw.replace("e-0", "e-")
    return str(v)


def number(v, default=0.0):
    try:
        if isinstance(v, str) and ("_" in v or not v.strip()):
            return default
        n = float(v)
        return n if math.isfinite(n) else default
    except (ValueError, TypeError, OverflowError):
        return default


def truth(v):
    return (
        v.lower() not in ("", "false", "0") if isinstance(v, str) else bool(number(v))
    )


def cmp(x, y):
    a, b = (number(x, None), number(y, None))
    if a is None or b is None:
        a, b = (text(x).lower(), text(y).lower())
    return (a > b) - (a < b)


def jsround(x):
    return math.floor(x + 0.5)


def clamp(x, a, b):
    return max(a, min(x, b))


def angle(x):
    return 180 - (180 - x) % 360


def utf(s):
    return s.encode("utf-16-le", "surrogatepass")


def contents(xs):
    ss = list(map(text, xs))
    return ("" if all((len(utf(s)) == 2 for s in ss)) else " ").join(ss)


def mathop(k, x):
    try:
        if k in ("sin", "cos", "tan"):
            return round(getattr(math, k)(math.radians(x)), 10)
        if k in ("asin", "acos", "atan"):
            return math.degrees(getattr(math, k)(x))
        return {
            "abs": abs,
            "floor": math.floor,
            "ceiling": math.ceil,
            "sqrt": math.sqrt,
            "ln": math.log,
            "log": math.log10,
            "e ^": math.exp,
            "10 ^": lambda v: 10.0**v,
        }[k](x)
    except (ValueError, OverflowError, KeyError):
        return 0


def tone(note, seconds, instrument, drum=False):
    hz = 440 * 2 ** ((clamp(note, 0, 127) - 69) / 12)
    rate = 22050
    count = int(rate * clamp(seconds, 0.01, 30))
    buf = array.array("h")
    seed = 17
    for i in range(count):
        phase = 2 * PI * hz * i / rate
        seed = 1664525 * seed + 1013904223 & 4294967295
        sample = math.sin(phase) + 0.32 * math.sin(phase * (2 + instrument % 5))
        if drum:
            sample = (0.5 * sample + (seed / 2**31 - 1)) * math.exp(-10 * i / count)
        buf.append(int(12000 * sample * min(1, i / 80, (count - i) / 200)))
    return buf.tobytes()


import colorsys


def transform(c, fx, x, y):
    w, h = c[5:7]
    e = lambda name: fx.get(name, 0)
    u, v = x / w, y / h
    if e("mosaic"):
        n = clamp(jsround(1 + abs(e("mosaic")) / 10), 1, 512)
        u, v = u * n % 1, v * n % 1
    if e("pixelate"):
        n = abs(e("pixelate")) / 10
        u, v = (math.floor(u * w / n) + 0.5) * n / w, (
            math.floor(v * h / n) + 0.5
        ) * n / h
    if e("whirl") or e("fisheye"):
        a, d = 2 * u - 1, 2 * v - 1
        r = math.hypot(a, d)
        theta = math.atan2(d, a) + math.radians(e("whirl")) * max(0, 1 - r) ** 2
        if 0 < r < 1:
            r **= max(0, 1 + e("fisheye") / 100)
        u, v = (1 + r * math.cos(theta)) / 2, (1 + r * math.sin(theta)) / 2
    i = 4 * (clamp(int(v * h), 0, h - 1) * w + clamp(int(u * w), 0, w - 1))
    red, green, blue, alpha = c[10][i : i + 4]
    if e("color"):
        hue, sat, val = colorsys.rgb_to_hsv(red, green, blue)
        red, green, blue = colorsys.hsv_to_rgb((hue + e("color") / 200) % 1, sat, val)
    return tuple(
        clamp(jsround(v + e("brightness") * 2.55), 0, 255) for v in (red, green, blue)
    ) + (
        clamp(jsround(alpha * (1 - e("ghost") / 100)), 0, 255),
    )


def over(top, base):
    a = top[3]
    return tuple((x * a + y * (255 - a) + 127) // 255 for x, y in zip(top, base))


def touching(world, s, obj=None, color=None, source=None):
    if obj == "_mouse_":
        return s.hit(world.mx, world.my)
    r = s.radius()
    edge = obj == "_edge_"
    if edge and abs(s.x) + r < 240 and abs(s.y) + r < 180:
        return False
    others = sorted(
        (
            t
            for t in world.actors
            if t is not s
            and not t.stage
            and t.visible
            and not t.dead
            and (obj is None or t.name == obj)
            and math.hypot(s.x - t.x, s.y - t.y) <= r + t.radius()
        ),
        key=lambda t: t.layer,
    )
    if obj and not edge and (not s.visible or not others):
        return False
    for i in range(math.floor(s.x - r), math.ceil(s.x + r)):
        for j in range(math.floor(s.y - r), math.ceil(s.y + r)):
            x, y = i + 0.5, j + 0.5
            if not edge and (abs(x) > 240 or abs(y) > 180):
                continue
            p = s.pixel(x, y)
            if not p[3]:
                continue
            if edge:
                if abs(x) >= 239.5 or abs(y) >= 179.5:
                    return True
            elif obj is not None:
                if any(t.hit(x, y) for t in others):
                    return True
            else:
                if source and bytes(p[:3]).hex() != source.lower().lstrip("#"):
                    continue
                rgb = over(world.stage.pixel(x, y), (255, 255, 255))
                for idx, (a, b, c, d, ink, width, alpha) in enumerate(world.lines):
                    if idx in world.stamps:
                        rgb = over(world.stamps[idx].pixel(x, y), rgb)
                        continue
                    u, v = c - a, d - b
                    f = clamp(
                        ((x - a) * u + (y - b) * v) / max(1e-12, u * u + v * v), 0, 1
                    )
                    if math.hypot(x - a - u * f, y - b - v * f) <= width / 2:
                        rgb = over(
                            (*bytes.fromhex(ink[1:]), jsround(255 * (1 - alpha / 100))),
                            rgb,
                        )
                for t in others:
                    rgb = over(t.pixel(x, y), rgb)
                if bytes(rgb).hex() == color.lower().lstrip("#"):
                    return True
    return False


class Actor:

    def __init__(self, t):
        self.spec = t
        (
            self.name,
            self.stage,
            self.x,
            self.y,
            self.direction,
            self.size,
            self.volume,
            self.visible,
            self.layer,
            self.style,
            self.costume,
            self.drag,
        ) = t["config"]
        self.variables = copy.deepcopy(t["variables"])
        self.lists = copy.deepcopy(t["lists"])
        self.watch = set(t["watches"])
        self.clone = False
        self.dead = False
        self.effects = {}
        self.audio = {}
        self.say = ""
        self.until = 0
        self.pen = False
        self.ink = "#0000ff"
        self.width = 1
        self.instrument = 1
        self.color = {
            "color": 66.66,
            "saturation": 100,
            "brightness": 100,
            "transparency": 0,
        }

    def skin(self):
        c = self.spec["costumes"]
        return c[self.costume % len(c)] if c else ["", "", 10, 10, "#000000"]

    def bounds(self):
        w, h = self.skin()[2:4]
        return (w * self.size / 200, h * self.size / 200)

    def radius(self):
        c = self.skin()
        if not c[1]:
            return math.hypot(*self.bounds())
        w, h, x, y, res = c[5:10]
        return (
            math.hypot(max(abs(x), abs(w - x)), max(abs(y), abs(h - y)))
            * self.size
            / (100 * res)
        )

    def pixel(self, x, y):
        c = self.skin()
        if not c[1]:
            w, h = self.bounds()
            return (
                0,
                0,
                0,
                (
                    255
                    if not self.stage and abs(self.x - x) <= w and abs(self.y - y) <= h
                    else 0
                ),
            )
        if self.size > 0:
            theta = math.radians(
                self.direction - 90 if self.style == "all around" else 0
            )
            a, d = (x - self.x) * 100 * c[9] / self.size, (self.y - y) * 100 * c[
                9
            ] / self.size
            u = c[7] + (math.cos(theta) * a + math.sin(theta) * d) * (
                -1 if self.style == "left-right" and self.direction < 0 else 1
            )
            v = c[8] + math.cos(theta) * d - math.sin(theta) * a
            if 0 <= u < c[5] and 0 <= v < c[6]:
                return transform(c, self.effects, u, v)
        return (0, 0, 0, 0)

    def hit(self, x, y):
        return bool(self.pixel(x, y)[3])


class World:

    def __init__(self, prog, notify=None, output=print):
        self.actors = [Actor(t) for t in prog]
        self.stage = self.actors[0]
        self.tempo = prog[0]["tempo"]
        self.notify = notify or (lambda *args: None)
        self.output = output
        self.jobs = []
        self.frame = 0
        self.timer = 0
        self.serial = 0
        self.keys = set()
        self.mx = self.my = 0
        self.down = False
        self.loudness = 0
        self.answer = ""
        self.answers = []
        self.asks = []
        self.lines = []
        self.stamps = {}
        self.sounds = []
        self.seed = 1
        self.edges = {}
        self.dragging = None
        self.started = False
        self.halted = False
        self.gui = None
        self.turbo = False

    def start(self):
        self.started = True
        self.fire("event_whenflagclicked")

    def random(self):
        self.seed = 1664525 * self.seed + 1013904223 & 4294967295
        return self.seed / 4294967296

    def owner(self, s, key, lists=False):
        field = "lists" if lists else "variables"
        return (
            self.stage
            if key not in getattr(s, field) and key in getattr(self.stage, field)
            else s
        )

    def var(self, s, key):
        return self.owner(s, key).variables.get(key, 0)

    def values(self, s, key):
        return self.owner(s, key, True).lists.setdefault(key, [])

    def find(self, name):
        return next(
            (
                s
                for s in self.actors
                if s.name == name or (name == "_stage_" and s.stage)
            ),
            None,
        )

    def xy(self, name):
        if name == "_mouse_":
            return (self.mx, self.my)
        if name == "_random_":
            return (
                math.floor(self.random() * 481) - 240,
                math.floor(self.random() * 361) - 180,
            )
        t = self.find(name)
        return (t.x, t.y) if t else (0, 0)

    def move(self, s, x, y):
        if s.pen:
            self.lines.append([s.x, s.y, x, y, s.ink, s.width, s.color["transparency"]])
        s.x, s.y = (x, y)

    def spawn(self, s, pc):
        self.serial += 1
        j = NS(
            id=self.serial,
            s=s,
            pc=pc,
            stack=[],
            args=[],
            calls=[],
            loops=[],
            warp=False,
            wake=0,
            wait=[],
            glide=None,
            done=False,
        )
        self.jobs.append(j)
        return j

    def fire(self, event, msg="", only=None):
        ids = []
        for s in self.actors:
            if s.dead or (only and s is not only):
                continue
            for op, key, pc, _ in s.spec["hats"]:
                if op == event and (
                    text(key).lower() == text(msg).lower()
                    or (event == "event_whenkeypressed" and key == "any")
                ):
                    ids.append(self.spawn(s, pc).id)
        return ids

    def broadcast(self, msg):
        return self.fire("event_whenbroadcastreceived", msg)

    def inputs(self, keys, mx, my, down):
        self.mx, self.my = (mx, my)
        for k in sorted(keys - self.keys):
            self.fire("event_whenkeypressed", k)
        if down and (not self.down):
            s = max(
                (s for s in self.actors if not s.stage and s.visible and s.hit(mx, my)),
                key=lambda s: s.layer,
                default=self.stage,
            )
            self.fire(
                "event_whenstageclicked" if s.stage else "event_whenthisspriteclicked",
                "",
                s,
            )
            if s.drag:
                self.dragging = s
        if not down:
            self.dragging = None
        if self.dragging:
            self.move(self.dragging, mx, my)
        self.down = down
        self.keys = keys

    def tick(self):
        if self.halted:
            return
        for s in self.actors:
            if s.until and self.frame >= s.until:
                s.say = ""
                s.until = 0
            for op, k, pc, check in s.spec["hats"]:
                if check >= 0:
                    j = self.spawn(s, check)
                    self.step(j)
                    self.jobs.pop()
                    key = (s, pc)
                    high = (
                        self.loudness
                        if k.lower() == "loudness"
                        else (self.frame - self.timer) / 30
                    ) > number(j.stack.pop())
                    if high and (not self.edges.get(key)):
                        self.spawn(s, pc)
                    self.edges[key] = high
        if self.asks and self.answers:
            self.answer = self.answers.pop(0)
            self.asks.pop(0)
        for j in self.jobs[:]:
            if (
                j.done
                or j.s.dead
                or self.frame < j.wake
                or any((a[0] == j.id for a in self.asks))
            ):
                continue
            if any(
                (t.id in j.wait and (not t.done) and (not t.s.dead) for t in self.jobs)
            ):
                continue
            j.wait = []
            if j.glide:
                t, x, y, u, v = j.glide
                fraction = min(1, (self.frame - t) / (j.wake_end - t))
                self.move(j.s, x + (u - x) * fraction, y + (v - y) * fraction)
                if fraction < 1:
                    continue
                j.glide = None
            try:
                self.step(j)
            except Exception as e:
                j.done = True
                self.notify(
                    "vm.error",
                    dict(
                        sprite=j.s.name,
                        opcode=j.s.spec["code"][j.pc - 1][0],
                        message=str(e),
                    ),
                )
                if self.output:
                    print(str(e), file=sys.stderr)
        self.actors[:] = [s for s in self.actors if not s.dead]
        self.jobs[:] = [j for j in self.jobs if not j.done and (not j.s.dead)]
        self.sounds[:] = [a for a in self.sounds if a[0] > self.frame]
        self.frame += 1

    def step(self, j):
        s = j.s
        stack = j.stack
        code = s.spec["code"]
        for _ in range(200000):
            op, k = code[j.pc]
            j.pc += 1
            if op == "push":
                stack.append(k)
            elif op == "get":
                stack.append(self.var(s, k))
            elif op == "list":
                stack.append(contents(self.values(s, k)))
            elif op == "arg":
                stack.append(j.args[k])
            elif op == "threshold":
                j.done = True
                return
            elif op == "jump":
                j.pc = k
            elif op in ("jf", "jt"):
                if truth(stack.pop()) == (op == "jt"):
                    j.pc = k
            elif op == "repeat":
                times = jsround(number(stack.pop()))
                if times <= 0:
                    j.pc = k
                else:
                    j.loops.append(times)
            elif op == "next":
                j.loops[-1] -= 1
                if j.loops[-1]:
                    j.pc = k
                else:
                    j.loops.pop()
                if not (j.warp or self.turbo):
                    return
            elif op == "yield":
                if not (j.warp or self.turbo):
                    return
            elif op == "call":
                pc, count, warp = s.spec["defs"][k]
                j.calls.append((j.pc, j.args, j.warp))
                j.args = stack[len(stack) - count :]
                del stack[len(stack) - count :]
                j.pc = pc
                j.warp |= warp
            elif op == "return":
                if not j.calls:
                    j.done = True
                    return
                j.pc, j.args, j.warp = j.calls.pop()
            elif op == "unsupported":
                self.notify(
                    "vm.error",
                    dict(sprite=s.name, opcode=k, message="4108 unsupported extension"),
                )
                print("4108: " + k, file=sys.stderr)
            elif op == "bridge":
                self.output(text(stack.pop()))
            else:
                args = stack[len(stack) - k :]
                del stack[len(stack) - k :]
                result = self.execute(s, j, op, *args)
                if result is not None:
                    stack.append(result)
                if (
                    j.done
                    or j.wake > self.frame
                    or j.wait
                    or j.glide
                    or any((a[0] == j.id for a in self.asks))
                ):
                    if j.wait and (
                        not any((t.id in j.wait and (not t.done) for t in self.jobs))
                    ):
                        j.wait = []
                        continue
                    return
        if j.warp:
            raise RuntimeError("warp instruction budget exceeded")

    def wait(self, j, seconds):
        if not j.warp:
            j.wake = self.frame + max(1, math.ceil(seconds * 30))

    def execute(self, s, j, op, a="", b="", c=""):
        x, y, z = (number(a), number(b), number(c))
        A, B = (text(a), text(b))
        lo = A.lower()
        if op.startswith("operator_"):
            if op == "operator_add":
                return x + y
            if op == "operator_subtract":
                return x - y
            if op == "operator_multiply":
                return x * y
            if op == "operator_divide":
                return x / y if y else math.copysign(math.inf, x) if x else math.nan
            if op == "operator_mod":
                return x % y if y else math.nan
            if op == "operator_random":
                l, h = sorted((x, y))
                r = self.random()
                return (
                    l + math.floor((h - l + 1) * r)
                    if l.is_integer() and h.is_integer()
                    else l + (h - l) * r
                )
            if op == "operator_gt":
                return cmp(a, b) > 0
            if op == "operator_lt":
                return cmp(a, b) < 0
            if op == "operator_equals":
                return cmp(a, b) == 0
            if op == "operator_and":
                return truth(a) and truth(b)
            if op == "operator_or":
                return truth(a) or truth(b)
            if op == "operator_not":
                return not truth(a)
            if op == "operator_join":
                return A + B
            if op == "operator_letter_of":
                return (
                    utf(B)[2 * int(x) - 2 : 2 * int(x)].decode("utf-16-le", "replace")
                    if x >= 1
                    else ""
                )
            if op == "operator_length":
                return len(utf(A)) // 2
            if op == "operator_contains":
                return B.lower() in lo
            if op == "operator_round":
                return jsround(x)
            if op == "operator_mathop":
                return mathop(A, y)
        if op.startswith("data_"):
            t = self.owner(s, A, "list" in op)
            if op == "data_variable":
                return self.var(s, A)
            if op in ("data_setvariableto", "data_changevariableby"):
                old = t.variables.get(A, 0)
                value = b if op == "data_setvariableto" else number(old) + y
                t.variables[A] = value
                if old != value or (
                    type(old) != type(value)
                    and isinstance(old, (str, bool)) != isinstance(value, (str, bool))
                ):
                    self.notify(
                        "vm.variable_changed",
                        dict(sprite=t.name, variable=A, old_value=old, new_value=value),
                    )
                return
            if op.startswith("data_show"):
                t.watch.add(A)
                return
            if op.startswith("data_hide"):
                t.watch.discard(A)
                return
            items = self.values(s, A)
            length = len(items)
            size = length + int(op == "data_insertatlist")
            idx = math.floor(y) - 1
            if B == "last":
                idx = size - 1
            if B in ("random", "any"):
                idx = math.floor(self.random() * size)
            valid = 0 <= idx < size
            if op == "data_listcontents":
                return contents(items)
            if op == "data_itemoflist":
                return items[idx] if valid else ""
            if op == "data_itemnumoflist":
                return next((i + 1 for i, v in enumerate(items) if not cmp(v, b)), 0)
            if op == "data_lengthoflist":
                return length
            if op == "data_listcontainsitem":
                return any((not cmp(v, b) for v in items))
            if op == "data_addtolist":
                items.append(b)
            elif op == "data_deletealloflist" or (
                op == "data_deleteoflist" and B == "all"
            ):
                items.clear()
            elif valid and op == "data_deleteoflist":
                items.pop(idx)
            elif valid and op == "data_insertatlist":
                items.insert(idx, c)
            elif valid and op == "data_replaceitemoflist":
                items[idx] = c
            return
        if op.startswith("motion_"):
            u, v = (s.x, s.y)
            if op == "motion_xposition":
                return s.x
            if op == "motion_yposition":
                return s.y
            if op == "motion_direction":
                return s.direction
            if op == "motion_movesteps":
                u += x * round(math.sin(math.radians(s.direction)), 12)
                v += x * round(math.cos(math.radians(s.direction)), 12)
            elif op == "motion_changexby":
                u += x
            elif op == "motion_changeyby":
                v += x
            elif op == "motion_setx":
                u = x
            elif op == "motion_sety":
                v = x
            elif op == "motion_gotoxy":
                u, v = (x, y)
            elif op == "motion_goto":
                u, v = self.xy(A)
            elif op in ("motion_glideto", "motion_glidesecstoxy"):
                u, v = self.xy(B) if op == "motion_glideto" else (y, z)
                if x > 0 and (not j.warp):
                    j.glide = (self.frame, s.x, s.y, u, v)
                    j.wake_end = self.frame + math.ceil(x * 30)
                    return
            elif op == "motion_ifonedgebounce":
                w, h = s.bounds()
                mx, my = (max(0, 240 - w), max(0, 180 - h))
                if abs(u) >= mx:
                    s.direction = angle(-s.direction)
                    u = clamp(u, -mx, mx)
                if abs(v) >= my:
                    s.direction = angle(180 - s.direction)
                    v = clamp(v, -my, my)
            elif op == "motion_setrotationstyle":
                s.style = A
                return
            elif op == "motion_pointtowards":
                tx, ty = self.xy(A)
                s.direction = angle(math.degrees(math.atan2(tx - u, ty - v)))
                return
            else:
                s.direction = angle(
                    x
                    if op == "motion_pointindirection"
                    else s.direction + x * (1 if op == "motion_turnright" else -1)
                )
                return
            self.move(s, u, v)
            return
        if op.startswith("looks_"):
            t = self.stage if "backdrop" in op else s
            if op.startswith(("looks_say", "looks_think")):
                s.say = A
                s.until = 0
                if self.output:
                    self.output(A)
                if op.endswith("secs"):
                    self.wait(j, y)
                    s.until = j.wake or self.frame + 1
            elif op == "looks_size":
                return s.size
            elif op in ("looks_show", "looks_hide"):
                s.visible = op == "looks_show"
            elif op in ("looks_changesizeby", "looks_setsizeto"):
                s.size = max(0, (s.size if "change" in op else 0) + x)
            elif op in ("looks_changeeffectby", "looks_seteffectto"):
                s.effects[lo] = (s.effects.get(lo, 0) if "change" in op else 0) + y
            elif op == "looks_cleargraphiceffects":
                s.effects.clear()
            elif op == "looks_gotofrontback":
                s.layer = (
                    max((t.layer for t in self.actors)) + 1
                    if lo == "front"
                    else min((t.layer for t in self.actors)) - 1
                )
            elif op == "looks_goforwardbackwardlayers":
                s.layer += int(y) * (1 if lo == "forward" else -1)
            elif op.endswith("numbername"):
                return t.skin()[0] if lo == "name" else t.costume + 1
            else:
                costumes = t.spec["costumes"]
                names = [c[0] for c in costumes]
                idx = (
                    names.index(A)
                    if A in names
                    else (
                        t.costume + 1
                        if "next" in op or lo.startswith("next")
                        else t.costume - 1 if lo.startswith("previous") else int(x) - 1
                    )
                )
                if names:
                    t.costume = idx % len(names)
                if "backdrop" in op:
                    ids = self.fire("event_whenbackdropswitchesto", t.skin()[0])
                    if op.endswith("andwait") and (not j.warp):
                        j.wait = ids
            return
        if op in ("event_broadcast", "event_broadcastandwait"):
            ids = self.broadcast(A)
            if op.endswith("andwait") and (not j.warp):
                j.wait = ids
        elif op == "control_wait":
            self.wait(j, x)
        elif op == "control_stop":
            if lo == "all":
                self.halted = True
            for q in self.jobs:
                if lo == "all" or (
                    q is j if lo == "this script" else q.s is s and q is not j
                ):
                    q.done = True
        elif op == "control_create_clone_of":
            t = s if A == "_myself_" else self.find(A)
            if t and (not t.stage) and (sum((v.clone for v in self.actors)) < 300):
                u = copy.deepcopy(t, {id(t.spec): t.spec})
                u.clone = True
                self.actors.append(u)
                self.fire("control_start_as_clone", "", u)
        elif op == "control_delete_this_clone":
            if s.clone:
                s.dead = True
                j.done = True
        elif op == "sensing_touchingobject":
            return touching(self, s, obj=A)
        elif op in ("sensing_touchingcolor", "sensing_coloristouchingcolor"):
            return touching(self, s, color=B or A, source=A if B else None)
        elif op == "sensing_distanceto":
            tx, ty = self.xy(A)
            return math.hypot(s.x - tx, s.y - ty)
        elif op == "sensing_askandwait":
            if not j.warp:
                self.asks.append((j.id, A))
        elif op == "sensing_answer":
            return self.answer
        elif op == "sensing_keypressed":
            return bool(self.keys) if lo == "any" else lo in self.keys
        elif op == "sensing_mousedown":
            return self.down
        elif op == "sensing_mousex":
            return self.mx
        elif op == "sensing_mousey":
            return self.my
        elif op == "sensing_setdragmode":
            s.drag = lo == "draggable"
        elif op == "sensing_loudness":
            return self.loudness
        elif op == "sensing_timer":
            return (self.frame - self.timer) / 30
        elif op == "sensing_resettimer":
            self.timer = self.frame
        elif op == "sensing_of":
            t = self.find(A)
            if not t:
                return 0
            return {
                "x position": t.x,
                "y position": t.y,
                "direction": t.direction,
                "costume #": t.costume + 1,
                "backdrop #": t.costume + 1,
                "costume name": t.skin()[0],
                "backdrop name": t.skin()[0],
                "volume": t.volume,
                "size": t.size,
            }.get(B.lower(), self.var(t, B))
        elif op == "sensing_current":
            d = datetime.datetime.now()
            return dict(
                year=d.year,
                month=d.month,
                date=d.day,
                dayofweek=(d.weekday() + 1) % 7 + 1,
                hour=d.hour,
                minute=d.minute,
                second=d.second,
            ).get(lo, 0)
        elif op == "sensing_dayssince2000":
            return (time.time() - 946684800) / 86400
        elif op == "sensing_username":
            return os.getenv("OB_USERNAME", "")
        elif op == "sound_volume":
            return s.volume
        elif op == "sound_stopallsounds":
            self.sounds.clear()
            if self.gui:
                self.gui.mixer.stop()
        elif op == "sound_cleareffects":
            s.audio.clear()
        elif op in ("sound_changeeffectby", "sound_seteffectto"):
            s.audio[lo] = clamp(
                (s.audio.get(lo, 0) if "change" in op else 0) + y, -360, 360
            )
        elif op in ("sound_changevolumeby", "sound_setvolumeto"):
            s.volume = clamp((s.volume if "change" in op else 0) + x, 0, 100)
        elif op in ("sound_play", "sound_playuntildone"):
            sounds = s.spec["sounds"]
            if sounds:
                _, path, dur = next(
                    (v for v in sounds if v[0] == A), sounds[(int(x) - 1) % len(sounds)]
                )
                dur /= 2 ** (s.audio.get("pitch", 0) / 120)
                self.play(s, path, dur)
                if op.endswith("done"):
                    self.wait(j, dur)
        elif op == "music_getTempo":
            return self.tempo
        elif op == "music_setInstrument":
            s.instrument = int(x)
        elif op in ("music_changeTempo", "music_setTempo"):
            self.tempo = clamp(x + (self.tempo if "change" in op else 0), 20, 500)
        elif op.startswith("music_"):
            rest = op == "music_restForBeats"
            secs = (x if rest else y) * 60 / self.tempo
            self.wait(j, secs)
            if not rest:
                self.play(s, tone(x, secs, s.instrument, "Drum" in op), secs)
        elif op == "pen_clear":
            self.lines.clear()
            self.stamps.clear()
        elif op == "pen_stamp":
            stamp = copy.copy(s)
            stamp.effects = s.effects.copy()
            stamp.say = ""
            stamp.visible = True
            self.stamps[len(self.lines)] = stamp
            self.lines.append([s.x, s.y, s.x, s.y, s.skin()[4], max(s.bounds()) * 2, 0])
        elif op in ("pen_penUp", "pen_penDown"):
            s.pen = op == "pen_penDown"
        elif op == "pen_setPenColorToColor":
            import colorsys

            s.ink = (
                lo
                if len(lo) == 7 and lo.startswith("#")
                else "#%06x" % (int(x) & 16777215)
            )
            rgb = [int(s.ink[i : i + 2], 16) / 255 for i in (1, 3, 5)]
            for key, value in zip(
                ("color", "saturation", "brightness"), colorsys.rgb_to_hsv(*rgb)
            ):
                s.color[key] = value * 100
        elif op in ("pen_setPenSizeTo", "pen_changePenSizeBy"):
            s.width = clamp(x + (s.width if "change" in op else 0), 1, 1200)
        elif op.startswith("pen_"):
            import colorsys

            key = lo if "Param" in op else "color" if "Hue" in op else "brightness"
            val = y if "Param" in op else x / 2
            val += s.color.get(key, 0) if "change" in op else 0
            s.color[key] = val % 100 if key == "color" else clamp(val, 0, 100)
            s.ink = "#%02x%02x%02x" % tuple(
                (
                    jsround(255 * u)
                    for u in colorsys.hsv_to_rgb(
                        *(
                            s.color[k] / 100
                            for k in ("color", "saturation", "brightness")
                        )
                    )
                )
            )
        else:
            raise RuntimeError("unknown instruction " + op)

    def play(self, s, data, secs):
        self.sounds.append((self.frame + math.ceil(secs * 30), s.name, data))
        if not self.gui:
            return
        m = self.gui.mixer
        if isinstance(data, bytes):
            samples = array.array("h", data)
            data = array.array("h", (v for v in samples for _ in range(2))).tobytes()
            snd = m.Sound(buffer=data)
        else:
            snd = m.Sound(data)
        pitch = 2 ** (s.audio.get("pitch", 0) / 120)
        if pitch != 1:
            buf = array.array("h", snd.get_raw())
            snd = m.Sound(
                buffer=array.array(
                    "h",
                    (
                        buf[2 * int(i * pitch) + channel]
                        for i in range(int(len(buf) / 2 / pitch))
                        for channel in range(2)
                    ),
                ).tobytes()
            )
        ch = snd.play()
        if os.getenv("OB_CAPTURE"):
            print("sound started=", bool(ch and ch.get_busy()), file=sys.stderr)
        if ch:
            pan = clamp(s.audio.get("pan", 0) / 100, -1, 1)
            ch.set_volume(
                s.volume / 100 * min(1, 1 - pan), s.volume / 100 * min(1, 1 + pan)
            )


def display(w):
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    import pygame as pg

    pg.mixer.pre_init(22050, -16, 2)
    pg.init()
    pg.display.set_caption("OneBlock")
    w.gui = pg
    screen = pg.display.set_mode((480, 360))
    clock = pg.time.Clock()
    font = pg.font.Font(None, 20)
    images = {}
    buf = ""

    def draw_text(msg, x, y):
        screen.blit(font.render(msg, True, "black", "white"), (x, y))

    def draw(s):
        if not s.visible:
            return
        c = s.skin()
        xy = (round(240 + s.x), round(180 - s.y))
        if c[1] and s.size > 0:
            key = (c[1], tuple(s.effects.items()))
            if key not in images:
                if len(images) > 128:
                    images.clear()
                data = (
                    c[10]
                    if not s.effects
                    else bytes(
                        v
                        for y in range(c[6])
                        for x in range(c[5])
                        for v in transform(c, s.effects, x + 0.5, y + 0.5)
                    )
                )
                images[key] = pg.image.frombuffer(
                    data, (c[5], c[6]), "RGBA"
                ).convert_alpha()
            scale = s.size / (100 * c[9])
            img = pg.transform.scale(
                images[key], (max(1, round(c[5] * scale)), max(1, round(c[6] * scale)))
            )
            center = pg.Vector2(c[5] / 2 - c[7], c[6] / 2 - c[8]) * scale
            if s.style == "all around":
                img = pg.transform.rotate(img, 90 - s.direction)
                center.rotate_ip(s.direction - 90)
            elif s.style == "left-right" and s.direction < 0:
                img = pg.transform.flip(img, True, False)
                center.x *= -1
            screen.blit(img, img.get_rect(center=center + xy))
        elif not s.stage:
            pg.draw.circle(screen, "orange", xy, max(1, round(s.size / 20)))
        if s.say:
            draw_text(s.say, xy[0], xy[1] - 25)

    keys = set()
    while not w.halted:
        for e in pg.event.get():
            if e.type == pg.QUIT:
                pg.quit()
                return
            if e.type in (pg.KEYDOWN, pg.KEYUP):
                if e.key == pg.K_ESCAPE:
                    pg.quit()
                    return
                key = pg.key.name(e.key)
                key += " arrow" if key in ("left", "right", "up", "down") else ""
                if e.type == pg.KEYUP:
                    keys.discard(key)
                    continue
                keys.add(key)
                if w.asks:
                    if e.key == pg.K_RETURN:
                        w.answers.append(buf)
                        buf = ""
                    elif e.key == pg.K_BACKSPACE:
                        buf = buf[:-1]
                    else:
                        buf += e.unicode
        x, y = pg.mouse.get_pos()
        w.inputs(set(keys), x - 240, 180 - y, pg.mouse.get_pressed()[0])
        w.tick()
        screen.fill("white")
        draw(w.stage)
        for i, (x, y, u, v, col, width, opacity) in enumerate(w.lines):
            if i in w.stamps:
                draw(w.stamps[i])
                continue
            if opacity >= 100:
                continue
            if opacity:
                layer = pg.Surface((480, 360), pg.SRCALPHA)
                pg.draw.line(
                    layer,
                    pg.Color(col),
                    (240 + x, 180 - y),
                    (240 + u, 180 - v),
                    max(1, int(width)),
                )
                layer.set_alpha(int(255 - 2.55 * opacity))
                screen.blit(layer, (0, 0))
            else:
                pg.draw.line(
                    screen,
                    col,
                    (240 + x, 180 - y),
                    (240 + u, 180 - v),
                    max(1, int(width)),
                )
        row = 0
        for s in sorted(w.actors, key=lambda s: s.layer):
            if not s.stage:
                draw(s)
            for k in sorted(s.watch):
                draw_text(
                    k
                    + ": "
                    + (contents(s.lists[k]) if k in s.lists else text(w.var(s, k))),
                    4,
                    row,
                )
                row += 20
        if w.asks:
            draw_text(w.asks[0][1] + " " + buf, 4, 335)
        pg.display.flip()
        if os.getenv("OB_CAPTURE") and w.frame > 60 and (keys or w.down):
            print(
                "input frame=%d keys=%d mouse=%d x=%g"
                % (w.frame, len(keys), w.down, w.actors[min(1, len(w.actors) - 1)].x),
                file=sys.stderr,
            )
        if os.getenv("OB_CAPTURE") and w.frame == 60:
            pg.image.save(screen, os.environ["OB_CAPTURE"])
            print(
                "frame=60 fps=%.2f audio=%s" % (clock.get_fps(), pg.mixer.get_init()),
                file=sys.stderr,
            )
        if os.getenv("OB_CAPTURE") and w.frame >= 95:
            break
        clock.tick(30)
    pg.quit()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--headless", action="store_true")
    p.add_argument("--frames", type=int, default=900)
    p.add_argument("--answer", action="append", default=[])
    p.add_argument("--key", action="append", default=[])
    p.add_argument("--mouse", type=int, nargs=3, default=[0, 0, 0])
    p.add_argument("--loudness", type=float, default=0)
    a = p.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    prog = json.loads(Path("program.json").read_text())
    for t in prog:
        for c in t["costumes"]:
            c.append(Path(c[1] + ".rgba").read_bytes())
    w = World(prog)
    w.start()
    w.answers = a.answer
    w.loudness = a.loudness
    if not a.headless:
        return display(w)
    w.inputs(set(a.key), a.mouse[0], a.mouse[1], bool(a.mouse[2]))
    for i in range(a.frames):
        if w.halted:
            break
        if w.asks and (not w.answers):
            w.answers.append(sys.stdin.readline().rstrip("\n"))
        w.tick()
