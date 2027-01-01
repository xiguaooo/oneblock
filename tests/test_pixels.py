import copy, json, tempfile, unittest, zipfile
from pathlib import Path
from ob.common import load, save
from ob.project import init, target, put_sprite, to_sb3, from_sb3, read_project
from ob.compiler import program, Report
from ob.runtime import World
from tests.test_compile import asset, flag, compile_run
from tests.test_roundtrip import fixture


class Regression(unittest.TestCase):
    def test_alpha_layers_effects(self):
        with tempfile.TemporaryDirectory(dir=".tmp") as tmp:
            d = Path(tmp).absolute()
            root = d / "src"
            init(root)

            def add(name, x, width, color, layer):
                svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="{width}" height="10" fill="{color}"/></svg>'
                t = target(name)
                t.update(
                    x=x,
                    layerOrder=layer,
                    costumes=[
                        dict(
                            asset(root, name, "svg", svg.encode()),
                            rotationCenterX=5,
                            rotationCenterY=5,
                        )
                    ],
                )
                if name == "Hero":
                    save(root / "sprites/Hero/sprite.json", t)
                else:
                    put_sprite(root, t, "")

            add("Hero", 0, 2, "#ff0000", 3)
            add("Foil", 5, 2, "#0000ff", 1)
            add("Cover", 5, 2, "#00ff00", 2)
            src = flag(
                """looks.say(sensing.touching("Foil"));motion.set_x(5);
              looks.say(sensing.touching("Foil"));looks.say(sensing.touching_color("#0000ff"));
              looks.say(sensing.color_touching_color("#ff0000","#00ff00"));
              looks.set_effect("ghost",100);looks.say(sensing.touching("Cover"));looks.clear_graphic_effects();
              looks.set_effect("brightness",100);looks.say(sensing.color_touching_color("#ffffff","#00ff00"));
              looks.clear_graphic_effects();looks.set_effect("color",100);looks.say(sensing.color_touching_color("#00ffff","#00ff00"));
              looks.clear_graphic_effects();looks.set_effect("mosaic",10);motion.set_x(0);looks.say(sensing.touching("Foil"));
              looks.clear_graphic_effects();looks.set_effect("pixelate",100);motion.set_x(5);looks.say(sensing.touching("Foil"));
              looks.clear_graphic_effects();looks.set_effect("whirl",20);looks.set_effect("fisheye",30);looks.say(sensing.touching("Foil"));"""
            )
            (root / "sprites/Hero/code.scratchdsl").write_text(src)
            compile_run(
                root,
                d,
                [],
                "false\ntrue\nfalse\ntrue\nfalse\ntrue\ntrue\ntrue\nfalse\ntrue\n",
            )

    def test_import_dynamic_menus_duplicate_definition_and_path(self):
        with tempfile.TemporaryDirectory(dir=".tmp") as tmp:
            d = Path(tmp)
            src = d / "case.sb3"
            obj, files = fixture(src, 2)
            t = obj["targets"][1]
            t["name"] = "A/B"
            g = t["blocks"]
            t["comments"] = {"c": dict(blockId="one", text="attached")}
            obj["customFlag"] = {"turbo": True}
            g["dup"] = copy.deepcopy(g["define"])
            g["dup"]["next"] = None
            g["dup"]["inputs"]["custom_block"][1] = "proto2"
            g["proto2"] = dict(g["proto"], parent="dup")
            g["one"]["next"] = "switch"
            g["switch"] = dict(
                opcode="looks_switchcostumeto",
                parent="one",
                next=None,
                inputs={"COSTUME": [3, [12, "score", "v"], [10, ""]]},
                fields={},
            )
            with zipfile.ZipFile(src, "w") as z:
                z.writestr("project.json", json.dumps(obj))
                for k, data in files.items():
                    z.writestr(k, data)
            from_sb3(src, d / "in")
            to_sb3(d / "in", d / "back.sb3")
            with zipfile.ZipFile(d / "back.sb3") as z:
                self.assertEqual(json.loads(z.read("project.json")), obj)
            self.assertFalse((d / "in/sprites/A").exists())
            self.assertEqual(program(d / "in", Report())[1]["config"][0], "A/B")

    def test_ember_bay_playthrough(self):
        prog = program(Path("showcase/EmberBay"), Report())
        out = []
        w = World(prog, output=out.append)
        w.start()

        def tick(keys=(), x=0, down=False):
            w.inputs(set(keys), x, -100, down)
            w.tick()

        for _ in range(60):
            tick()
        self.assertEqual(out, ["LIGHTS 1"])
        tick(["p"])
        tick()
        before = w.find("Skipper").x
        for _ in range(5):
            tick(["d"])
        self.assertEqual(w.find("Skipper").x, before)
        tick(["p"])
        tick(["d"])
        self.assertGreater(w.find("Skipper").x, before)
        for _ in range(240):
            tick()
        self.assertEqual(w.stage.variables["state"], 3)
        self.assertEqual(len(w.stage.lists["log"]), 1)
        tick(["r"])
        tick()
        self.assertEqual(w.stage.variables["lives"], 3)
        for _ in range(800):
            targets = sorted(
                [s for s in w.actors if s.clone and s.visible and s.y > -130],
                key=lambda s: s.y,
            )
            x = 0
            if targets:
                first = targets[0]
                x = first.x
                if first.variables["kind"]:
                    x = -180 if x >= 0 else 180
            tick(x=x, down=True)
            if w.stage.variables["state"] == 3:
                break
        self.assertEqual(w.stage.variables["score"], 12, out)
        self.assertEqual(w.stage.lists["log"][-1], 12)
