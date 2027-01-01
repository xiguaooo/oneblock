import io, json, hashlib, zipfile, tempfile, unittest, wave
from pathlib import Path
from ob.project import from_sb3, to_sb3, prim, init
from ob.ir import parse, render
from ob.common import Error, load
from ob.compiler import program, Report
from ob.runtime import World
from tests.test_compile import compile_run


def block(op, parent=None, next=None, inputs=None, fields=None, **extra):
    d = dict(opcode=op, parent=parent, next=next, inputs=inputs or {}, fields=fields or {}, shadow=False, topLevel=parent is None)
    if not parent:
        d.update(x=12, y=-40)
    d.update(extra)
    return d


def fixture(file, case):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><circle cx="10" cy="10" r="10" fill="#f07720"/></svg>'
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setparams((1, 2, 8000, 0, 'NONE', 'NONE'))
        w.writeframes(b'\x00\x00' * 80)
    files = {}

    def asset(name, ext, data):
        md = hashlib.md5(data).hexdigest()
        key = md + '.' + ext
        files[key] = data
        return dict(name=name, assetId=md, md5ext=key, dataFormat=ext)
    costume = dict(asset('橙', 'svg', svg), rotationCenterX=10, rotationCenterY=10, bitmapResolution=1)
    sound = dict(asset('tap', 'wav', buf.getvalue()), rate=8000, sampleCount=80)
    stage = dict(isStage=True, name='Stage', variables={'v': ['score', 8, True]}, lists={'l': ['queue', ['猫', 2]]}, broadcasts={'m': 'go'}, blocks={}, comments={}, costumes=[costume], sounds=[], volume=80, tempo=90, currentCostume=0, layerOrder=0)
    g = {'flag': block('event_whenflagclicked', next='one', x=40, y=88)}
    sprite = dict(isStage=False, name='Hero', variables={'v2': ['local', 22]}, lists={}, broadcasts={}, blocks=g, comments={}, costumes=[costume], sounds=[sound], x=-30, y=8, direction=-90, size=97, currentCostume=0, visible=True, layerOrder=1, rotationStyle='left-right')
    if case == 1:
        g.update(one=block('motion_movesteps', 'flag', 'label', {'STEPS': [3, 'plus', [4, '10']]}), plus=block('operator_add', 'one', inputs={'NUM1': [1, [4, '1.50']], 'NUM2': [1, [5, '2']]}), label=block('looks_say', 'one', 'send', {'MESSAGE': [3, [12, 'score', 'v'], [10, '']]}), send=block('event_broadcast', 'label', inputs={'BROADCAST_INPUT': [1, [11, 'go', 'm']]}), rx=block('event_whenbroadcastreceived', next='reply', fields={'BROADCAST_OPTION': ['go', 'm']}, x=-90, y=210), reply=block('looks_say', 'rx', inputs={'MESSAGE': [3, [13, 'queue', 'l'], [10, '语']]}), monitor=[12, 'score', 'v', 2, 4])
    elif case == 2:
        m = dict(tagName='mutation', children=[], proccode='hop %s if %b', argumentids='["h","check"]', warp='true')
        g.update(one=block('procedures_call', 'flag', inputs={'h': [1, [6, '9']], 'check': [2, 'bool']}, mutation=m), bool=block('operator_lt', 'one', inputs={'OPERAND1': [1, [7, '-2']], 'OPERAND2': [1, [8, '70']]}), define=block('procedures_definition', next='if', inputs={'custom_block': [1, 'proto']}, x=300, y=-27), proto=block('procedures_prototype', 'define', inputs={'h': [1, 'rh'], 'check': [1, 'rc']}, shadow=True, mutation=dict(m, argumentnames='["height","valid"]', argumentdefaults='["0","false"]')), rh=block('argument_reporter_string_number', 'proto', fields={'VALUE': ['height', None]}, shadow=True), rc=block('argument_reporter_boolean', 'proto', fields={'VALUE': ['valid', None]}, shadow=True), cond=block('argument_reporter_boolean', 'if', fields={'VALUE': ['valid', None]}), show=block('looks_say', 'if', inputs={'MESSAGE': [3, 'read', [10, '']]}), read=block('argument_reporter_string_number', 'show', fields={'VALUE': ['height', None]}))
        g['if'] = block('control_if', 'define', inputs={'CONDITION': [2, 'cond'], 'SUBSTACK': [2, 'show']})
    else:
        g.update(one=block('pen_setPenColorToColor', 'flag', 'extra', {'COLOR': [1, [9, '#ff0044']]}), extra=block('lab_unknown', 'one', 'tail', {'TEXT': [1, [10, '中文\n"☀"']]}, {'MODE': ['A', None]}, mutation={'opaque': {'k': True}}, customData=[None, False, 3]), tail=block('looks_say', 'extra', inputs={'MESSAGE': [1, [10, 'tail']]}))
    obj = dict(targets=[stage, sprite], monitors=[dict(id='v', mode='default', opcode='data_variable', params={'VARIABLE': 'score'}, visible=True, x=8, y=9)], extensions=['pen', 'lab'], meta={'semver': '3.0.0', 'vm': 'test', 'agent': 'fixture'}, extensionURLs={'lab': 'offline'})
    with zipfile.ZipFile(file, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('project.json', json.dumps(obj))
        for k, v in files.items():
            z.writestr(k, v)
    return (obj, files)


class Roundtrip(unittest.TestCase):

    def test_three_archives(self):
        for case in (1, 2, 3):
            with self.subTest(case=case), tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
                d = Path(tmp)
                src = d / 'a.sb3'
                obj, files = fixture(src, case)
                from_sb3(src, d / 'a')
                to_sb3(d / 'a', d / 'b.sb3')
                from_sb3(d / 'b.sb3', d / 'b')
                with zipfile.ZipFile(d / 'b.sb3') as z:
                    self.assertEqual(json.loads(z.read('project.json')), obj)
                    self.assertEqual({k: z.read(k) for k in files}, files)
                for name in ['Stage', 'Hero']:
                    p = 'sprites/' + name + '/'
                    first = (d / 'a' / p / 'code.scratchdsl').read_text()
                    self.assertEqual(first, (d / 'b' / p / 'code.scratchdsl').read_text())
                    self.assertEqual(load(d / 'a' / p / 'sprite.json'), load(d / 'b' / p / 'sprite.json'))
                    self.assertEqual(render(parse(first, ['pen', 'lab'])), first)
                self.assertEqual(len(list((d / 'a/assets').iterdir())), 2)
                self.assertIn('@pos(40, 88)', first)
                if case == 1:
                    self.assertIn('#BROADCAST:"go"', first)
                    self.assertIn('operator.add', first)
                    compile_run(src, d, [], '8\n猫2\n')
                if case == 2:
                    self.assertIn('@custom.define hop(height, valid) warp', first)
                    compile_run(src, d, [], '9\n')
                if case == 3:
                    self.assertIn('@raw("lab_unknown"', first)
                    compile_run(src, d, [], 'tail\n', warning='4108: lab_unknown')
                print(f'  sb3 #{case}: full JSON, assets, re-import, canonical IR and both executables OK', flush=True)

    def test_edit_export(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            d = Path(tmp)
            obj, _ = fixture(d / 'x.sb3', 2)
            from_sb3(d / 'x.sb3', d / 'x')
            src = d / 'x/sprites/Hero/code.scratchdsl'
            self.assertIn('~9', src.read_text())
            src.write_text(src.read_text().replace('~9', '~11').replace('40, 88', '100, 200'))
            to_sb3(d / 'x', d / 'y.sb3')
            from_sb3(d / 'y.sb3', d / 'y')
            ir = (d / 'y/sprites/Hero/code.scratchdsl').read_text()
            self.assertIn('@pos(100, 200)', ir)
            self.assertIn('~11', ir)
            t = load(d / 'y/sprites/Hero/sprite.json')
            self.assertEqual(t['blocks']['one']['inputs']['h'], [1, [6, '11']])
            self.assertEqual(set(t['blocks']), set(obj['targets'][1]['blocks']))
            m = next((b['mutation'] for b in t['blocks'].values() if b['opcode'] == 'procedures_prototype'))
            self.assertEqual(m, obj['targets'][1]['blocks']['proto']['mutation'])
            out = []
            w = World(program(d / 'y', Report()), output=out.append)
            w.start()
            w.tick()
            self.assertEqual(out, ['11'])

    def test_scratchdsl_to_sb3(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            d = Path(tmp)
            init(d / 'x')
            p = d / 'x/sprites/Hero/code.scratchdsl'
            p.write_text('@pos(-2, 9) @event.when_green_flag(){var score=1; custom.add(5);looks.say(#VARIABLE:"score");} @custom.define add(n) warp {control.repeat(n){data.change_variable_by("score",1);}}')
            to_sb3(d / 'x', d / 'new.sb3')
            from_sb3(d / 'new.sb3', d / 'y')
            output = []
            w = World(program(d / 'y', Report()), output=output.append)
            w.start()
            w.tick()
            self.assertEqual(output, ['6'])

    def test_errors_and_shadows(self):
        for k in range(4, 9):
            self.assertEqual(prim([k, '-1.50']), -1.5)
        for k, v in [(9, '#000000'), (10, '')]:
            self.assertEqual(prim([k, v]), v)
        for k, r in [(11, 'BROADCAST'), (12, 'VARIABLE'), (13, 'LIST')]:
            self.assertEqual(prim([k, 'name', 'id']).a, [r, 'name'])
        for code, s in [(4001, '@event.when_green_flag( {'), (4002, '@event.when_green_flag(){motion.fly();}'), (4003, '@event.when_green_flag(){@raw("lab_test",{});}'), (4003, '@event.when_green_flag(){pen.clear();}'), (4004, '@event.when_green_flag(){motion.move_steps(dx=3);}'), (4004, '@event.when_green_flag(){data.set_variable(#LIST:"L",1);}'), (4005, '@pos(0.1,2) @event.when_green_flag(){}')]:
            with self.assertRaises(Error) as ctx:
                parse(s)
            self.assertEqual(ctx.exception.code, code)
