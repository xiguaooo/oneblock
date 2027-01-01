'SB3 graph <-> script trees. Keep original serialization details alongside target metadata.'
import re, json, math, zipfile, io, hashlib, copy, mimetypes

from .common import safe, namecheck, require, save, load, sha, atomic, dump, Error
from .ir import Node, parse, render
from .ops import OPS
ASSET = re.compile('([a-f0-9]{32})\\.(svg|png|jpg|jpeg|gif|bmp|wav|mp3|ogg|webp|webm|mp4)')


def asset_meta(path):
    m = ASSET.fullmatch(path.name)
    require(m, 2005, 'invalid asset path')
    data = path.read_bytes()
    require(hashlib.md5(data).hexdigest() == m[1], 5003, 'asset digest mismatch')
    return dict(md5=m[1], ext=m[2], path='assets/' + path.name, size_bytes=len(data), sha256=sha(data), mime_type=mimetypes.guess_type(path.name)[0] or 'application/octet-stream')


def target(name, stage=False):
    t = dict(name=name, isStage=stage, blocks={}, variables={}, lists={}, broadcasts={}, comments={}, costumes=[], sounds=[], currentCostume=0, volume=100, layerOrder=int(not stage))
    if stage:
        t.update(tempo=60, videoTransparency=50, videoState='on', textToSpeechLanguage=None)
    else:
        t.update(x=0, y=0, direction=90, rotationStyle='all around', size=100, visible=True, draggable=False)
    return t


def layout(root):
    for path in ['assets', 'sprites', '.oneblock/checkpoints']:
        safe(root, path).mkdir(parents=True, exist_ok=True)


def put_sprite(root, t, src, directory=None):
    p = safe(root, 'sprites', namecheck(directory or t['name']))
    p.mkdir(parents=True, exist_ok=False)
    save(p / 'sprite.json', t)
    atomic(p / 'code.scratchdsl', src.encode())


def init(root, hero=True):
    require(not root.exists() or not any(root.iterdir()), 3002, 'destination not empty')
    layout(root)
    names = ['Stage'] + (['Hero'] if hero else [])
    save(root / 'project.json', dict(name=root.name, schema_version='1.0.0', sprites=names, extensions=[], monitors=[], meta={'semver': '3.0.0', 'vm': '1.0.0', 'agent': 'oneblock'}))
    for name in names:
        put_sprite(root, target(name, name == 'Stage'), '')


def sprite_names(root):
    d = safe(root, 'sprites')
    index = load(safe(root, 'project.json')).get('sprites', [])
    present = {namecheck(p.name) for p in d.iterdir() if safe(d, p.name).is_dir()}
    names = [s if isinstance(s, str) else s['name'] for s in index]
    return [s for s in names if s in present] + sorted(present - set(names))


def read_project(root, override=None):
    meta = load(safe(root, 'project.json'))
    ts = []
    for name in sprite_names(root):
        d = safe(root, 'sprites', name)
        t = load(safe(d, 'sprite.json'))
        require(t['name'] == meta.get('_display_names', {}).get(name, name), 5003, 'inconsistent target name')
        t.setdefault('isStage', t.pop('is_stage', False))
        t.setdefault('blocks', {})
        src = override[1] if override and override[0] == name else safe(d, 'code.scratchdsl').read_bytes().decode()
        ts.append((t, parse(src, meta.get('extensions', []), False)))
    require(sum((t['isStage'] for t, _ in ts)) == 1, 5003, 'expected one stage')
    return (meta, ts)


def as_id(name, fallback):
    return name if name.isidentifier() and name not in ('true', 'false') else fallback


def prim(v):
    if not isinstance(v, list):
        return v if v is not None else ''
    k, x = v[:2]
    if k in range(4, 9):
        try:
            f = float(x)
            if math.isfinite(f):
                return int(x) if re.fullmatch('-?\\d+', str(x)) else f
        except (ValueError, TypeError):
            pass
        return x
    if k in (9, 10):
        return x
    if k in (11, 12, 13):
        return Node('ref', [('BROADCAST', 'VARIABLE', 'LIST')[k - 11], x])
    raise Error(4004, 'unknown shadow ' + str(k))
MENUS = {'motion_goto_menu', 'motion_glideto_menu', 'motion_pointtowards_menu', 'looks_costume', 'looks_backdrops', 'sound_sounds_menu', 'control_create_clone_of_menu', 'sensing_touchingobjectmenu', 'sensing_distancetomenu', 'sensing_keyoptions', 'sensing_of_object_menu', 'music_menu_DRUM', 'music_menu_INSTRUMENT', 'pen_menu_colorParam'}


def procedures(graph):
    result = {}
    for b in graph.values():
        if not isinstance(b, dict) or b.get('opcode') != 'procedures_prototype':
            continue
        m = b['mutation']
        code = m['proccode']
        prefix = re.split('%[sbn]', code)[0].strip()
        name = as_id(prefix, 'proc_' + sha(code.encode())[:10])
        if name in [z[0] for z in result.values()]:
            name += '_' + sha(code.encode())[:8]
        args = json.loads(m.get('argumentnames', '[]'))
        ids = json.loads(m.get('argumentids', '[]'))
        names = [as_id(a, 'arg_' + str(i)) for i, a in enumerate(args)]
        if len(set(names)) != len(names):
            names = ['arg_' + str(i) for i in range(len(args))]
        result[code] = (name, names, str(m.get('warp', 'false')).lower() == 'true', ids, args, m)
    return result


class Decoder:

    def __init__(self, t):
        self.g = t['blocks']
        self.procs = procedures(self.g)
        self.params = {}
        self.visited = set()
        self.source_ids = {}

    def value(self, v):
        if isinstance(v, str) and v in self.g:
            return self.block(v)
        return prim(v)

    def block(self, bid):
        value = self.decode(bid)
        if isinstance(value, Node):
            self.source_ids[id(value)] = bid
        return value

    def decode(self, bid):
        require(bid not in self.visited, 4004, 'cyclic or shared Scratch block')
        self.visited.add(bid)
        b = self.g[bid]
        if isinstance(b, list):
            return prim(b)
        op = b['opcode']
        f = b.get('fields', {})
        inputs = b.get('inputs', {})

        def inp(k, default=''):
            pair = inputs.get(k, [1, default])
            return pair[1] if len(pair) > 1 else default
        if op in MENUS and f:
            return next(iter(f.values()))[0]
        if op.startswith('argument_reporter_'):
            arg = f['VALUE'][0]
            return Node('id', [self.params.get(arg, as_id(arg, 'arg'))])
        if op == 'procedures_definition':
            code = self.g[inp('custom_block')]['mutation']['proccode']
            name, args, warp, ids, orig, _ = self.procs[code]
            self.params = dict(zip(orig, args))
            return Node('def', [name, args, warp])
        if op == 'procedures_call' and b.get('mutation', {}).get('proccode') in self.procs:
            name, _, _, ids, _, _ = self.procs[b['mutation']['proccode']]
            return Node('call', [name] + [self.value(inp(k)) for k in ids])
        if op not in OPS:
            return Node(op, raw=b)
        a = []
        for slot in OPS[op].slots:
            if slot.startswith('@'):
                k = slot[1:]
                value = f.get(k, [''])[0]
                if k in ('LIST', 'VARIABLE', 'BROADCAST_OPTION'):
                    value = Node('ref', [k.split('_')[0], value])
            else:
                value = self.value(inp(slot, False if slot == 'CONDITION' else ''))
            a.append(value)
        n = Node(op, a)
        if OPS[op].kind == 'block':
            n.body = self.chain(inp('SUBSTACK'))
            n.alt = self.chain(inp('SUBSTACK2'))
        return n

    def chain(self, bid):
        out = []
        while bid:
            n = self.block(bid)
            require(isinstance(n, Node), 4004, 'invalid stack')
            out.append(n)
            bid = self.g[bid].get('next')
        return out

    def scripts(self):
        out = []
        defined = set()
        for bid, b in self.g.items():
            if not isinstance(b, dict) or not b.get('topLevel'):
                continue
            self.params = {}
            op = b['opcode']
            if op == 'procedures_definition' or (op in OPS and OPS[op].kind == 'hat'):
                n = self.block(bid)
                if n.op == 'def':
                    # TurboWarp may retain an extra disconnected definition.
                    while n.a[0] in defined:
                        n.a[0] += '_duplicate'
                    defined.add(n.a[0])
                n.body = self.chain(b.get('next'))
            else:
                n = Node(op, raw=b)
            n.pos = tuple((int(b.get(k, 0)) for k in ('x', 'y')))
            out.append(n)
        return out


def from_sb3(file, root):
    require(not root.exists() or not any(root.iterdir()), 3002, 'destination not empty')
    with zipfile.ZipFile(file) as z:
        require(sum((i.file_size for i in z.infolist())) <= 512 * 1024 ** 2, 1005, 'archive too large')
        obj = json.loads(z.read('project.json').decode())
        targets = obj.pop('targets')
        names = []
        decoded = []
        display = {}
        for t in targets:
            try:
                name = namecheck(t['name'])
            except Error:
                name = 'sprite_' + sha(t['name'].encode())[:16]
                display[name] = t['name']
            require(name.casefold() not in names, 3002, 'duplicate sprite')
            names.append(name.casefold())
            src = render(Decoder(t).scripts())
            require(render(parse(src, obj.get('extensions', []), False)) == src, 4001, 'unstable IR')
            decoded.append((t, src, name))
        files = {}
        for i in z.infolist():
            if i.filename == 'project.json' or i.is_dir():
                continue
            name = namecheck(i.filename)
            m = ASSET.fullmatch(name)
            require(m, 2005, 'unexpected archive member')
            data = z.read(i)
            require(hashlib.md5(data).hexdigest() == m[1], 3006, 'invalid asset digest')
            files[name] = data
        for t in targets:
            for a in t.get('costumes', []) + t.get('sounds', []):
                require(a.get('md5ext', a.get('assetId', '') + '.' + a.get('dataFormat', '')) in files, 3006, 'missing asset')
        layout(root)
        for name, data in files.items():
            atomic(safe(root, 'assets', name), data)
        for t, src, name in decoded:
            put_sprite(root, t, src, name)
        saved = {k: obj[k] for k in ('sprites', 'name', 'schema_version', '_display_names') if k in obj}
        obj.update(name=file.stem, schema_version='1.0.0', sprites=[d[2] for d in decoded], _display_names=display, _sb3_fields=saved)
        save(root / 'project.json', obj)


def label(x):
    return x.a[-1] if isinstance(x, Node) else x


class Encoder:

    def __init__(self, t, stage):
        self.t = t
        self.stage = stage
        self.old = t['blocks']
        self.g = {}
        self.idx = 0
        self.params = {}
        self.defs = {v[0]: v for v in procedures(self.old).values()}

    def fresh(self):
        while True:
            self.idx += 1
            k = 'ob_' + str(self.idx)
            if k not in self.old and k not in self.g:
                return k

    def symbol(self, kind, name):
        key = {'VARIABLE': 'variables', 'LIST': 'lists', 'BROADCAST': 'broadcasts'}[kind]
        for t in (self.t, self.stage):
            for k, v in t.get(key, {}).items():
                if (v if key == 'broadcasts' else v[0]) == name:
                    return k
        dest = self.stage if kind == 'BROADCAST' else self.t
        k = sha(dump([dest['name'], kind, name]).encode())[:20]
        dest.setdefault(key, {})[k] = name if kind == 'BROADCAST' else [name, [] if kind == 'LIST' else 0]
        return k

    def base(self, op, parent, shadow=False):
        k = self.fresh()
        self.g[k] = dict(opcode=op, next=None, parent=parent, inputs={}, fields={}, shadow=shadow, topLevel=parent is None)
        return (k, self.g[k])

    def input(self, v, parent, slot):
        if isinstance(v, Node):
            if v.op == 'id':
                if v.a[0] in self.params:
                    name, boolean = self.params[v.a[0]]
                    k, b = self.base('argument_reporter_' + ('boolean' if boolean else 'string_number'), parent)
                    b['fields']['VALUE'] = [name, None]
                    return [2, k]
                v = Node('ref', ['VARIABLE', v.a[0]])
            if v.op == 'ref':
                kind, name = v.a
                if kind in ('VARIABLE', 'LIST', 'BROADCAST'):
                    return [1 if kind == 'BROADCAST' else 2, [{'VARIABLE': 12, 'LIST': 13, 'BROADCAST': 11}[kind], name, self.symbol(kind, name)]]
                v = name
            else:
                return [2, self.block(v, parent)]
        if isinstance(v, bool):
            return [2, self.block(Node('operator_equals', [1, int(v)]), parent)]
        if slot == 'BROADCAST_INPUT':
            return [1, [11, str(v), self.symbol('BROADCAST', str(v))]]
        if slot.startswith('COLOR') and isinstance(v, str) and v.startswith('#'):
            return [1, [9, v]]
        if isinstance(v, str):
            return [1, [10, v]]
        return [1, [4, str(v)]]

    def chain(self, nodes, parent):
        first = None
        for n in nodes:
            k = self.block(n, parent)
            if first is None:
                first = k
            else:
                self.g[parent]['next'] = k
            parent = k
        return first

    def block(self, n, parent):
        op = n.op
        if op == 'var':
            return self.block(Node('data_setvariableto', n.a), parent)
        if op == 'event_whenthisspriteclicked' and self.t['isStage']:
            op = 'event_whenstageclicked'
        if op in ('def', 'call'):
            op = 'procedures_definition' if op == 'def' else 'procedures_call'
        k, b = self.base(op, parent)
        fields = b['fields']
        inputs = b['inputs']
        if n.raw is not None:
            raw = copy.deepcopy(n.raw)
            if 'inputs' not in raw and 'fields' not in raw and ('opcode' not in raw):
                for slot, v in raw.items():
                    inputs[slot] = self.input(v, k, slot)
            else:
                b.update(raw, opcode=op, parent=parent, topLevel=parent is None, next=None)

                def retain(child, p):
                    if not isinstance(child, str) or child not in self.old or child in self.g:
                        return
                    val = copy.deepcopy(self.old[child])
                    self.g[child] = val
                    if isinstance(val, dict):
                        val['parent'] = p
                        retain(val.get('next'), child)
                        for pair in val.get('inputs', {}).values():
                            for sub in pair[1:]:
                                retain(sub, child)
                for pair in b['inputs'].values():
                    for sub in pair[1:]:
                        retain(sub, k)
                if parent is None:
                    b['next'] = raw.get('next')
                    retain(b['next'], k)
        elif n.op in ('def', 'call'):
            name, args, warp, ids, orig, m = self.defs[n.a[0]]
            if n.op == 'def':
                pk, proto = self.base('procedures_prototype', k, True)
                inputs['custom_block'] = [1, pk]
                proto['mutation'] = m
                bools = [x == '%b' for x in re.findall('%[sbn]', m['proccode'])]
                self.params = {}
                for i, (arg, aid, old) in enumerate(zip(args, ids, orig)):
                    boolean = i < len(bools) and bools[i]
                    self.params[arg] = (old, boolean)
                    ak, ab = self.base('argument_reporter_' + ('boolean' if boolean else 'string_number'), pk, True)
                    ab['fields']['VALUE'] = [old, None]
                    proto['inputs'][aid] = [1, ak]
            else:
                b['mutation'] = {key: v for key, v in m.items() if key not in ('argumentnames', 'argumentdefaults')}
                for aid, v in zip(ids, n.a[1:]):
                    inputs[aid] = self.input(v, k, aid)
        else:
            for slot, v in zip(OPS[op].slots, n.a):
                if slot.startswith('@'):
                    key = slot[1:]
                    val = label(v)
                    ref = key.split('_')[0]
                    fields[key] = [val, self.symbol(ref, val) if ref in ('VARIABLE', 'LIST', 'BROADCAST') else None]
                else:
                    inputs[slot] = self.input(v, k, slot)
            for slot, branch in [('SUBSTACK', n.body), ('SUBSTACK2', n.alt)]:
                if branch and parent is not None:
                    inputs[slot] = [2, self.chain(branch, k)]
        if parent is None:
            b.update(x=n.pos[0], y=n.pos[1])
            if n.body:
                b['next'] = self.chain(n.body, k)
        return k

    def patch(self, decoder, before, after):
        # Preserve IDs, comments and obscured shadows on same-shape edits.
        graph = copy.deepcopy(self.old)

        def visit(old, new):
            if not isinstance(new, Node) or old.op != new.op or old.raw != new.raw:
                return False
            if old.op in ('ref', 'id'):
                return old.a == new.a
            bid = decoder.source_ids.get(id(old))
            b = graph.get(bid)
            if not b:
                return False
            if old.pos != new.pos:
                b.update(x=new.pos[0], y=new.pos[1])
            if old.raw is not None:
                return True
            if old.op == 'def':
                if old.a != new.a:
                    return False
                args = []
            elif old.op == 'call':
                if old.a[0] != new.a[0]:
                    return False
                args = list(zip(self.defs[old.a[0]][3], old.a[1:], new.a[1:]))
            else:
                args = list(zip(OPS[old.op].slots, old.a, new.a))
            for key, a, v in args:
                if isinstance(a, Node):
                    if not visit(a, v):
                        return False
                elif isinstance(v, Node):
                    return False
                elif a != v or type(a) != type(v):
                    if key.startswith('@'):
                        if key[1:] not in b.get('fields', {}) or key == '@BROADCAST_OPTION':
                            return False
                        b['fields'][key[1:]][0] = v
                    else:
                        cell = b.get('inputs', {}).get(key, [None, None])[1]
                        if isinstance(cell, str) and graph.get(cell, {}).get('opcode') in MENUS:
                            next(iter(graph[cell]['fields'].values()))[0] = v
                        elif isinstance(cell, list) and 4 <= cell[0] <= 10 and (type(v) == type(a)):
                            cell[1] = str(v) if isinstance(cell[1], str) else v
                        else:
                            return False
            return branches(old.body, new.body) and branches(old.alt, new.alt)

        def branches(a, b):
            return len(a) == len(b) and all((visit(x, y) for x, y in zip(a, b)))
        return graph if branches(before, after) else None

    def encode(self, nodes):
        decoder = Decoder(self.t)
        original = decoder.scripts()
        if render(original) == render(nodes):
            return self.old
        patched = self.patch(decoder, original, nodes)
        if patched is not None:
            return patched
        for n in nodes:
            if n.op != 'def':
                continue
            name, args, warp = n.a
            prev = self.defs.get(name)
            if prev and prev[1] == args:
                prev[-1]['warp'] = str(warp).lower()
                continue
            ids = [self.fresh() for _ in args]
            m = dict(tagName='mutation', children=[], proccode=name + ' %s' * len(args), argumentids=dump(ids), argumentnames=dump(args), argumentdefaults=dump([''] * len(args)), warp=str(warp).lower())
            self.defs[name] = (name, args, warp, ids, args, m)
        for n in nodes:
            self.params = {}
            self.block(n, None)
        self.g.update({k: b for k, b in self.old.items() if isinstance(b, list)})
        return self.g


def to_sb3(root, dest):
    meta, ts = read_project(root)
    stage = next((t for t, _ in ts if t['isStage']))
    for k in ('name', 'schema_version', 'sprites', '_display_names'):
        meta.pop(k, None)
    meta.update(meta.pop('_sb3_fields', {}))
    meta['targets'] = []
    for t, ns in ts:
        t['blocks'] = Encoder(t, stage).encode(ns)
        meta['targets'].append(t)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('project.json', dump(meta))
        for p in sorted(safe(root, 'assets').iterdir()):
            if p.name.startswith('.'):
                continue
            asset_meta(safe(root, 'assets', p.name))
            z.write(p, p.name)
    atomic(dest, buf.getvalue())
    return dict(size_bytes=buf.tell(), sha256=sha(buf.getvalue()))
