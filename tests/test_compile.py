import hashlib, os, subprocess, sys, tempfile, unittest, wave, io
from pathlib import Path
from ob.project import init, read_project, to_sb3
from ob.common import save, load
from ob.compiler import program, Report
from ob.runtime import World
from ob.ir import walk
from ob.ops import OPS, CORE


def flag(body):
    return "@event.when_green_flag() {\n" + body + "\n}\n"


def say(*expressions):
    return "\n".join(("looks.say(" + e + ");" for e in expressions))


cases = {
    "loops": (
        flag(
            """var value = 0;
control.repeat(3){data.change_variable_by("value",2);}
control.if(operator.equals(value,6)){looks.say(value);}else{looks.say("wrong");}
control.repeat_until(operator.gt(value,7)){data.change_variable_by("value",1);}
control.wait_until(operator.equals(value,8));control.if(true){looks.say(value);}
"""
            + say(
                "operator.mod(-1,5)",
                "operator.mod(1,-5)",
                'operator.add("junk",true)',
                "operator.divide(4,2)",
                'operator.multiply("",4)',
                "operator.round(-1.5)",
                'operator.math_op("10 ^",2)',
                "operator.pick_random(5,5)",
                "operator.divide(0,0)",
                "operator.add(operator.divide(0,0),4)",
            )
        ),
        "6\n8\n4\n-4\n1\n2\n0\n-1\n100\n5\nNaN\n4\n",
    ),
    "strings": (
        flag(
            say(
                'operator.join("hello ",false)',
                'operator.length_of("鱼🐱")',
                'operator.letter_of(2,"A鱼")',
                'operator.letter_of(0,"A")',
                'operator.equals("ABC","abc")',
                'operator.contains("CAFÉ","af")',
                'operator.lt("12","9")',
                'operator.and(true,operator.not("false"))',
                'operator.or(0,"")',
                'operator.subtract("-2",3)',
                'operator.equals("CAFÉ","café")',
                "operator.divide(1,3)",
                "operator.divide(1,1000000)",
            )
        ),
        "hello false\n3\n鱼\n\ntrue\ntrue\nfalse\ntrue\nfalse\n-5\ntrue\n0.3333333333333333\n0.000001\n",
    ),
    "lists": (
        flag(
            """data.list_add(#LIST:"L", "a"); data.list_add("L", "c");data.list_insert("L",2,"b");data.show_list("L");looks.say(data.list_contents("L")); data.list_replace("L",1,"aa");looks.say(data.list_item("L",1));looks.say(data.list_item("L",0));looks.say(data.list_index_of("L","B"));looks.say(data.list_contains("L","B"));data.list_delete("L","last");looks.say(data.list_length("L"));looks.say(#LIST:"L");data.list_clear("L");data.hide_list("L");looks.say(data.list_length("L"));"""
        ),
        "abc\naa\n\n2\ntrue\n2\naa b\n0\n",
    ),
    "warp": (
        flag(
            'var n=0;custom.jump(4);looks.say(n);control.repeat(2){data.change_variable_by("n",1);}looks.say(n);'
        )
        + flag('looks.say("parallel");')
        + """@custom.define jump(h) warp { control.repeat(~h) {data.change_variable_by(#VARIABLE:"n",1);} control.wait(9); }""",
        "4\nparallel\n6\n",
    ),
    "broadcast": (
        flag(
            'event.broadcast_and_wait(#BROADCAST:"tick");looks.say("done");event.broadcast("more");'
        )
        + """@event.when_broadcast_received(broadcast_input=#BROADCAST:"tick"){control.wait(0.1);looks.say("waited");}
@event.when_broadcast_received("tick"){looks.say("second");}
@event.when_broadcast_received("more"){looks.say("end");}""",
        "second\nwaited\ndone\nend\n",
    ),
    "clone": (
        flag('var a=5;control.create_clone("_myself_");control.wait(0.2);looks.say(a);')
        + '@event.when_clone_start(){data.set_variable("a",12);looks.say(data.variable("a"));control.delete_this_clone();looks.say("oops");}',
        "12\n5\n",
    ),
    "ask": (
        flag(
            'sensing.ask_and_wait("Name?");looks.say(operator.join("Hello, ",sensing.answer()));'
        ),
        "Hello, Ada\n",
    ),
    "pen": (
        flag(
            """pen.clear();pen.set_size(2);pen.change_size_by(2);pen.set_color("#00aa33");pen.pen_down();motion.go_to_xy(45,0);pen.pen_up();looks.say(sensing.touching_color("#00aa33"));looks.say(sensing.color_touching_color("#000000","#00aa33"));pen.stamp();pen.set_color_param("brightness",80);pen.change_color_param_by("color",5);pen.set_hue(30);pen.change_hue_by(2);pen.set_shade(180);pen.change_shade_by(1);looks.say(motion.x_position());"""
        ),
        "true\ntrue\n45\n",
    ),
    "motion": (
        flag(
            """motion.set_rotation_style("left-right");motion.point_in_direction(90);motion.turn_left(45);motion.turn_right(45);motion.move_steps(260);looks.say(sensing.touching("_edge_"));motion.if_on_edge_bounce();looks.say(motion.direction());motion.set_x(3);motion.set_y(4);looks.say(sensing.distance_to("Stage"));motion.change_x_by(2);motion.change_y_by(-2);looks.say(motion.y_position());motion.glide_to_xy(0.1,1,2);looks.say(motion.x_position());motion.glide_to(0.1,"_mouse_");motion.point_towards("Stage");motion.go_to("_mouse_");looks.say(sensing.touching("_mouse_"));looks.say(sensing.property_of("Hero","x position"));"""
        ),
        "true\n-90\n5\n2\n1\ntrue\n12\n",
    ),
    "looks_sound": (
        flag(
            """looks.hide();looks.show();looks.go_to_layer("front");looks.shift_layers("backward",2);looks.set_effect("GHOST",25);looks.change_effect_by("GHOST",5);looks.clear_graphic_effects();looks.set_size(120);looks.change_size_by(-5);looks.say(looks.size());looks.say_for_secs("s",0.1);looks.think("t");looks.think_for_secs("u",0.1);looks.switch_costume("two");looks.say(looks.costume_info("name"));looks.next_costume();looks.say(looks.costume_info("number"));looks.switch_backdrop("b");looks.say(looks.backdrop_info("name"));looks.next_backdrop();looks.switch_backdrop_and_wait("b");sound.set_volume(95);sound.change_volume_by(10);looks.say(sound.volume());sound.set_sound_effect("pitch",10);sound.change_sound_effect_by("pan",10);sound.clear_sound_effects();sound.start_sound("tap");sound.play_sound_until_done("tap");sound.stop_all_sounds();music.set_tempo(120);music.change_tempo_by(-20);music.set_instrument(4);music.play_note(60,0.1);music.play_drum(3,0.1);music.rest(0.1);looks.say(music.tempo());"""
        )
        + '@event.when_backdrop_switches("b"){looks.say("bg");}',
        "115\ns\nt\nu\ntwo\n1\nb\nbg\nbg\n100\n100\n",
    ),
    "inputs": (
        flag(
            """sensing.reset_timer();sensing.set_drag_mode("draggable");var n=0;data.show_variable("n");data.hide_variable("n");looks.say(sensing.timer());looks.say(sensing.key_pressed("a"));looks.say(sensing.mouse_x());looks.say(sensing.mouse_y());looks.say(sensing.mouse_down());looks.say(sensing.loudness());looks.say(sensing.username());looks.say(operator.gt(sensing.current_time("YEAR"),2000));looks.say(operator.gt(sensing.days_since_2000(),0));control.forever {data.change_variable_by("n",1);control.if(operator.equals(n,2)){control.stop("this script");}}"""
        )
        + """@event.when_key_pressed("a"){looks.say("key");}
@event.when_greater_than("LOUDNESS",5){looks.say("loud");}
@event.when_clicked(){looks.say("click");}""",
        "0\ntrue\n0\n0\ntrue\n8\ntester\ntrue\ntrue\nkey\nclick\nloud\n",
    ),
    "stage_click": (flag('control.wait(0.1);looks.say("end");'), "stage\nend\n"),
}


cases.update(
    {
        "recursive_warp": (
            flag("var acc=1;custom.fact(6);looks.say(acc);") + """
@custom.define fact(n) warp {
  control.if(operator.gt(~n,1)){custom.mul(~n);custom.fact(operator.subtract(~n,1));}
}
@custom.define mul(v) warp {data.set_variable("acc",operator.multiply(acc,~v));}
""",
            "720\n",
        ),
        "clone_wave": (
            flag("var id=0;custom.wave();control.wait(0.6);looks.say(id);") + """
@custom.define wave() warp {control.repeat(12){data.change_variable_by("id",1);control.create_clone("_myself_");}}
@event.when_clone_start(){control.wait(operator.divide(operator.subtract(13,id),30));looks.say(id);control.delete_this_clone();looks.say("leak");}
""",
            "12\n11\n10\n9\n8\n7\n6\n5\n4\n3\n2\n1\n12\n",
        ),
        "wait_chain": (
            flag('event.broadcast_and_wait("start");looks.say("end");') + """
@event.when_broadcast_received("start"){event.broadcast_and_wait("inner");looks.say("outer");}
@event.when_broadcast_received("inner"){event.broadcast_and_wait("leaf");looks.say("inner");}
@event.when_broadcast_received("leaf"){control.wait(0.1);looks.say("leaf");}
""",
            "leaf\ninner\nouter\nend\n",
        ),
        "list_coercion": (
            flag(
                """data.list_add("L","007");data.list_add("L","猫");data.list_add("L",true);
looks.say(data.list_index_of("L",7));looks.say(operator.join(data.list_item("L",2),operator.add(data.list_item("L",1),data.list_item("L",3))));
data.list_replace("L","last","A");looks.say(operator.contains(data.list_contents("L"),"猫 a"));looks.say(data.list_item("L",4));"""
            ),
            "1\n猫8\ntrue\n\n",
        ),
        "dynamic_event": (
            flag(
                'var tag="DO";event.broadcast_and_wait(operator.join(tag,operator.mod(-1,3)));looks.say("back");'
            )
            + """
@event.when_broadcast_received("do2"){looks.say("dispatch");}
""",
            "dispatch\nback\n",
        ),
    }
)


def asset(root, name, ext, blob):
    md5 = hashlib.md5(blob).hexdigest()
    key = md5 + "." + ext
    (root / "assets" / key).write_bytes(blob)
    return dict(name=name, assetId=md5, md5ext=key, dataFormat=ext)


def fixture(root, case, src):
    init(root)
    meta = load(root / "project.json")
    meta["extensions"] = ["music", "pen"]
    save(root / "project.json", meta)
    (root / "sprites/Hero/code.scratchdsl").write_text(src)
    if case == "stage_click":
        (root / "sprites/Stage/code.scratchdsl").write_text(
            '@event.when_stage_clicked(){looks.say("stage");}'
        )
    if case == "looks_sound":
        f = io.BytesIO()
        with wave.open(f, "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", "NONE"))
            w.writeframes(b"\x00\x00" * 160)
        for name, names in [("Stage", ["a", "b"]), ("Hero", ["one", "two"])]:
            p = root / "sprites" / name / "sprite.json"
            t = load(p)
            t["costumes"] = [
                asset(
                    root,
                    k,
                    "svg",
                    f'<svg width="10" height="10" xmlns="http://www.w3.org/2000/svg"><title>{k}</title></svg>'.encode(),
                )
                for k in names
            ]
            t["sounds"] = [
                dict(
                    asset(root, "tap", "wav", f.getvalue()), sampleCount=160, rate=8000
                )
            ]
            save(p, t)


def run(cmd, rc=0, stdin=""):
    r = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        input=stdin,
        timeout=100,
        env={**os.environ, "OB_USERNAME": "tester", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    if r.returncode != rc:
        raise AssertionError(f"{cmd}: {r.returncode}\n{r.stdout}\n{r.stderr[-2600:]}")
    return r


TARGETS = ("python", "cpp", "js", "rust", "java")


def command(lang, project):
    if lang == "cpp":
        run(
            [
                "g++",
                "-std=c++17",
                "-DOB_HEADLESS",
                project / "main.cpp",
                "-o",
                project / "game",
            ]
        )
        return [project / "game"]
    if lang == "rust":
        run(
            [
                "cargo",
                "build",
                "--offline",
                "--locked",
                "--no-default-features",
                "--manifest-path",
                project / "Cargo.toml",
            ]
        )
        return [project / "target/debug/oneblock-player", "--headless"]
    if lang == "java":
        run(["javac", "-encoding", "UTF-8", project / "Main.java"])
        return ["java", "-cp", project, "Main", "--headless"]
    if lang == "js":
        return ["node", project / "main.js", "--headless"]
    return [sys.executable, project / "main.py", "--headless"]


def compile_run(src, out, args, expected, extra=(), warning=None):
    from concurrent.futures import ThreadPoolExecutor

    def build(lang):
        project = out / lang
        run([sys.executable, "oneblock-cc", src, "-o", project, "-t", lang, *extra])
        report = load(project / "lowering-report.json")
        assert report["can_emit_output"] and (
            extra or warning or not report["diagnostics"]
        ), report
        r = run([*command(lang, project), "--frames", "70", *args])
        if warning:
            assert warning in r.stderr, (lang, r.stderr)
        else:
            assert not r.stderr, (lang, r.stderr)
        assert r.stdout == expected, (lang, r.stdout, expected)
        return r.stdout

    with ThreadPoolExecutor(max_workers=5) as pool:
        outputs = list(pool.map(build, TARGETS))
    assert len(set(outputs)) == 1
    return outputs[0]


class Compile(unittest.TestCase):

    def test_reference_table(self):
        documented = set(Path("tests/reference-opcodes.txt").read_text().split())
        structural = {
            "procedures_definition",
            "procedures_prototype",
            "procedures_call",
        }
        self.assertEqual(
            documented, structural | {k for k in OPS if k.split("_")[0] in CORE}
        )
        self.assertEqual(len(documented), 124)

    def test_programs(self):
        covered = set()
        for name, (src, expected) in cases.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory(
                dir=Path.cwd()
            ) as tmp:
                root = Path(tmp) / "src"
                fixture(root, name, src)
                args = (
                    [
                        "--answer",
                        "Ada",
                        "--key",
                        "a",
                        "--loudness",
                        "8",
                        "--mouse",
                        "0",
                        "0",
                        "1",
                    ]
                    if name == "inputs"
                    else ["--mouse", "12", "6", "1", "--answer", "Ada"]
                )
                for t, ns in read_project(root)[1]:
                    covered.update((n.op for n in walk(ns)))
                if name == "broadcast":
                    to_sb3(root, Path(tmp) / "input.sb3")
                    root = Path(tmp) / "input.sb3"
                output = compile_run(root, Path(tmp), args, expected)
                print(
                    f"  {name}: Python == C++ == JS == Rust == Java == {output!r}",
                    flush=True,
                )
        self.assertEqual(set(OPS) - covered, set())
        print(f"  reached DSL input coverage: {len(OPS)} registered forms", flush=True)

    def test_memory_and_frame_behavior(self):
        for name in ("pen", "warp", "looks_sound", "clone"):
            with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
                root = Path(tmp)
                fixture(root, name, cases[name][0])
                out = []
                w = World(program(root, Report()), output=out.append)
                w.start()
                w.tick()
                if name == "warp":
                    self.assertEqual(out, ["4", "parallel"])
                    self.assertEqual(w.actors[-1].variables["n"], 5)
                if name == "pen":
                    self.assertEqual(w.lines[0], [0, 0, 45, 0, "#00aa33", 4, 0])
                    self.assertEqual(len(w.lines), 2)
                    self.assertEqual(w.stamps[1].x, 45)
                    self.assertIsNot(w.stamps[1], w.actors[-1])
                if name == "clone":
                    self.assertEqual(len(w.actors), 3)
                    w.tick()
                    self.assertEqual(len(w.actors), 2)
                if name == "looks_sound":
                    played = []
                    for _ in range(20):
                        w.tick()
                        played.extend((v[2] for v in w.sounds))
                    self.assertTrue(
                        any((isinstance(b, str) and b.endswith(".wav") for b in played))
                    )
                    self.assertTrue(
                        any((isinstance(b, bytes) and any(b) for b in played))
                    )

    def test_lowering(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            d = Path(tmp)
            src = d / "input"
            init(src)
            p = src / "sprites/Hero/code.scratchdsl"
            meta = load(src / "project.json")
            meta["extensions"] = [
                "blue",
                "native",
                "text2speech",
                "translate",
                "videoSensing",
                "microbit",
            ]
            save(src / "project.json", meta)
            p.write_text(flag('@raw("blue_led",{});looks.say("kept");'))
            compile_run(src, d, ["--frames", "5"], "kept\n", warning="4108: blue_led")
            r = load(d / "cpp/lowering-report.json")
            self.assertEqual(r["summary"], dict(block=0, lower=0, stub=1, bridge=0))
            self.assertEqual(r["diagnostics"][0]["code"], 4108)
            p.write_text(
                flag(
                    "".join(
                        (
                            '@raw("' + k + '",{});'
                            for k in (
                                "native_pointer",
                                "native_thread",
                                "native_eval",
                                "native_read",
                            )
                        )
                    )
                )
            )
            for lang in TARGETS:
                target = d / ("blocked_" + lang)
                run([sys.executable, "oneblock-cc", src, "-o", target, "-t", lang], 2)
                self.assertEqual(
                    [f.name for f in target.iterdir()], ["lowering-report.json"]
                )
                r = load(target / "lowering-report.json")
                self.assertFalse(r["can_emit_output"])
                self.assertEqual(
                    [v["code"] for v in r["diagnostics"]], [4101, 4102, 4103, 4106]
                )
            p.write_text(
                flag(
                    '@raw("native_trace",{"v":1});@raw("blue_say",{"TEXT":"mapped"});@raw("blue_try",{"status":1});looks.say(err);looks.say(9007199254740993);looks.say('
                    + "operator.add(1," * 8
                    + "1"
                    + ")" * 8
                    + ");"
                )
            )
            mf = d / "mapping.json"
            save(
                mf,
                {
                    "native_trace": {"kind": "native", "bridge": "stdout"},
                    "blue_say": {"map": "looks_say", "slots": {"MESSAGE": "TEXT"}},
                    "blue_try": {"kind": "try_status", "flag": "err"},
                },
            )
            compile_run(
                src,
                d,
                [],
                '{"v":1}\nmapped\ntrue\n9007199254740992\n9\n',
                ["--manifest", mf, "--native"],
            )
            r = load(d / "cpp/lowering-report.json")
            self.assertEqual(r["summary"], dict(block=0, bridge=1, lower=3, stub=0))
            self.assertEqual(
                [v["code"] for v in r["diagnostics"]], [4106, 4107, 4104, 4105]
            )
            p.write_text(
                flag(
                    "".join(
                        (
                            '@raw("' + k + '",{});'
                            for k in (
                                "text2speech_speakAndWait",
                                "translate_getTranslate",
                                "videoSensing_videoOn",
                                "microbit_displaySymbol",
                            )
                        )
                    )
                )
            )
            report = Report()
            program(src, report)
            self.assertEqual(report.result()["summary"]["stub"], 4)
