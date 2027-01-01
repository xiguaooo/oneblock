'ScratchDSL recursive descent, canonical formatter and structural diff.'
import re, json, math, difflib
from dataclasses import dataclass, field
from .ops import OPS, NAMES, CORE, EXT
from .common import Error, require, dump, sha


@dataclass
class Node:
    op: str
    a: list = field(default_factory=list)
    body: list = field(default_factory=list)
    alt: list = field(default_factory=list)
    pos: tuple = (0, 0)
    raw: dict = None
    line: int = 1


def walk(nodes):
    for n in nodes:
        if isinstance(n, Node):
            yield n
            yield from walk(n.a)
            yield from walk(n.body)
            yield from walk(n.alt)


def blocks(nodes):
    return [n for n in walk(nodes) if n.op not in ('ref', 'id')]
TOKEN = re.compile('\\s+|"(?:[^"\\\\\\n]|\\\\.)*"|-?(?:0|[1-9]\\d*)(?:\\.\\d+)?(?:[Ee][-+]?\\d+)?|[^\\W\\d]\\w*|.', re.UNICODE)
REFS = {'VARIABLE', 'LIST', 'BROADCAST', 'COSTUME', 'SOUND', 'SPRITE'}


def literal(s):
    try:
        v = json.loads(s)
        require(not isinstance(v, float) or math.isfinite(v), 4004, 'non-finite number')
        return v
    except ValueError:
        raise Error(4001, 'invalid literal')


class Parser:

    def __init__(self, text, extensions=(), strict=True):
        self.src = text
        self.ext = set(extensions)
        self.strict = strict
        self.t = []
        line = 1
        for m in TOKEN.finditer(text):
            if not m[0].isspace():
                self.t.append((m[0], m.start(), line))
            line += m[0].count('\n')
        self.t.extend([('', len(text), line)] * 3)
        self.i = 0
        self.defs = {}
        self.calls = []

    def err(self, code=4001, msg='syntax error'):
        _, off, line = self.t[self.i]
        raise Error(code, msg, dict(line=line, column=off - self.src.rfind('\n', 0, off)))

    def peek(self, k=0):
        return self.t[self.i + k][0]

    def take(self, expect=None):
        x = self.peek()
        if not x or (expect is not None and x != expect):
            self.err(msg='expected ' + str(expect))
        self.i += 1
        return x

    def eat(self, x):
        if self.peek() == x:
            self.i += 1
            return True
        return False

    def ident(self):
        if not self.peek().isidentifier():
            self.err(msg='expected identifier')
        return self.take()

    def string(self):
        if not self.peek().startswith('"'):
            self.err(msg='expected string')
        return literal(self.take())

    def pos(self):
        try:
            self.take('(')
            x = self.take()
            self.take(',')
            y = self.take()
            self.take(')')
            if not all((re.fullmatch('-?\\d+', s) for s in (x, y))):
                self.err()
            return (int(x), int(y))
        except (Error, ValueError):
            self.err(4005, 'invalid @pos')

    def parse(self):
        scripts = []
        while self.peek():
            self.take('@')
            xy = (0, 0)
            if self.eat('pos'):
                xy = self.pos()
                self.take('@')
            line = self.t[self.i][2]
            if self.eat('custom'):
                self.take('.')
                self.take('define')
                name = self.ident()
                params = []
                self.take('(')
                if not self.eat(')'):
                    while True:
                        params.append(self.ident())
                        if self.eat(')'):
                            break
                        self.take(',')
                if name in self.defs or len(set(params)) != len(params):
                    self.err(4004, 'duplicate procedure or parameter')
                self.defs[name] = params
                n = Node('def', [name, params, self.eat('warp')], line=line)
            elif self.peek() == 'event':
                n = self.call('hat')
            elif self.peek() == 'raw':
                n = self.raw()
                self.take(';')
                n.pos = xy
                scripts.append(n)
                continue
            else:
                self.err(msg='expected event or definition')
            n.pos = xy
            n.body = self.body()
            scripts.append(n)
        for call, args in self.calls:
            params = self.defs.get(call.a[0])
            if params is None:
                self.err(4002, 'unknown custom procedure')
            call.a.extend(self.order(args, params, params))
        return scripts

    def body(self):
        self.take('{')
        out = []
        while not self.eat('}'):
            line = self.t[self.i][2]
            if self.eat('var'):
                name = self.ident()
                self.take('=')
                n = Node('var', [name, self.value()], line=line)
            elif self.eat('@'):
                n = self.raw()
            else:
                n = self.call('cmd')
                if n.op in OPS and OPS[n.op].kind == 'block':
                    n.body = self.body()
                    if n.op == 'control_if' and self.eat('else'):
                        n.op = 'control_if_else'
                        n.alt = self.body()
                    out.append(n)
                    continue
            self.take(';')
            out.append(n)
        return out

    def raw(self):
        line = self.t[self.i][2]
        self.take('raw')
        self.take('(')
        op = self.string()
        self.take(',')
        if not op or self.peek() != '{':
            self.err()
        start = self.t[self.i][1]
        try:
            obj, end = json.JSONDecoder(parse_constant=lambda _: self.err()).raw_decode(self.src, start)
        except ValueError:
            self.err(msg='invalid raw object')
        while self.t[self.i][1] < end:
            self.i += 1
        self.take(')')
        cat = op.split('_')[0]
        if self.strict:
            if cat in CORE and op not in OPS and (op not in ('procedures_call', 'procedures_definition', 'procedures_prototype', 'argument_reporter_boolean', 'argument_reporter_string_number')):
                self.err(4002, op)
            if cat not in CORE and cat not in self.ext:
                self.err(4003, op)
        return Node(op, raw=obj, line=line)

    def value(self):
        self.eat('~')
        x = self.peek()
        if self.eat('#'):
            k = self.ident()
            self.take(':')
            if k not in REFS:
                self.err(4004, 'invalid reference')
            return Node('ref', [k, self.string()])
        if self.eat('@'):
            return self.raw()
        if x.startswith('"') or x in ('true', 'false') or re.match('[-0-9]', x):
            return literal(self.take())
        if self.peek(1) == '.':
            return self.call('expr')
        return Node('id', [self.ident()])

    def order(self, pairs, names, slots):
        out = {}
        aliases = {s.lstrip('@').lower(): k for k, s in zip(names, slots)}
        if names and slots[0] in ('@VARIABLE', '@LIST'):
            aliases['name'] = names[0]
        if names and slots[0] == '@BROADCAST_OPTION':
            aliases['broadcast_input'] = 'msg'
        aliases.update({'val': 'value', 'sound': 'name', 'object': 'target'})
        for i, (k, v) in enumerate(pairs):
            if k is None:
                k = names[i] if i < len(names) else ''
            if k not in names:
                k = aliases.get(k, k)
            if k not in names or k in out:
                self.err(4004, 'unexpected argument ' + k)
            idx = names.index(k)
            slot = slots[idx]
            if slot.startswith('@') and (not (isinstance(v, str) or (isinstance(v, Node) and v.op == 'ref'))):
                self.err(4004, 'field requires a name')
            if isinstance(v, Node) and v.op == 'ref':
                expected = {'@VARIABLE': 'VARIABLE', '@LIST': 'LIST', '@BROADCAST_OPTION': 'BROADCAST', 'COSTUME': 'COSTUME', 'SOUND_MENU': 'SOUND'}.get(slot)
                if expected and expected != v.a[0] and not (slot in ('COSTUME', 'SOUND_MENU') and v.a[0] in ('VARIABLE', 'LIST')):
                    self.err(4004, 'reference type mismatch')
            out[k] = v
        if len(out) != len(names):
            self.err(4004, 'missing arguments')
        return [out[k] for k in names]

    def call(self, kind):
        line = self.t[self.i][2]
        cat = self.ident()
        self.take('.')
        stem = self.ident()
        name = cat + '.' + stem
        op = NAMES.get(name)
        pairs = []
        if cat in EXT and self.strict and (cat not in self.ext):
            self.err(4003, cat)
        if not op and cat != 'custom':
            self.err(4002, name)
        if op != 'control_forever' or self.peek() == '(':
            self.take('(')
            if not self.eat(')'):
                while True:
                    key = None
                    if self.peek(1) == '=':
                        key = self.ident()
                        self.take('=')
                    pairs.append((key, self.value()))
                    if self.eat(')'):
                        break
                    self.take(',')
        if cat == 'custom' and kind == 'cmd':
            n = Node('call', [stem], line=line)
            self.calls.append((n, pairs))
            return n
        if not op or not (OPS[op].kind == kind or (kind == 'cmd' and OPS[op].kind == 'block')):
            self.err(4004, 'wrong block shape')
        spec = OPS[op]
        return Node(op, self.order(pairs, spec.args, spec.slots), line=line)


def parse(src, extensions=(), strict=True):
    require(isinstance(src, str))
    require('\r' not in src, 4001, 'expected LF')
    try:
        return Parser(src, extensions, strict).parse()
    except RecursionError:
        raise Error(4001, 'nesting limit')


def fmt(v, scalar=True):
    if not isinstance(v, Node):
        return ('~' if scalar else '') + dump(v)
    if v.raw is not None:
        return '@raw(' + dump(v.op) + ', ' + dump(v.raw) + ')'
    if v.op == 'ref':
        return '#' + v.a[0] + ':' + dump(v.a[1])
    if v.op == 'id':
        return ('~' if scalar else '') + v.a[0]
    if v.op == 'var':
        return 'var ' + v.a[0] + ' = ' + fmt(v.a[1], False)
    if v.op == 'def':
        return '@custom.define ' + v.a[0] + '(' + ', '.join(v.a[1]) + ')' + (' warp' if v.a[2] else '')
    if v.op == 'call':
        return 'custom.' + v.a[0] + '(' + ', '.join((fmt(x) for x in v.a[1:])) + ')'
    s = OPS[v.op]
    if s.kind == 'block':
        return 'control.forever' if not v.a else s.name.replace('if_else', 'if') + '(' + fmt(v.a[0]) + ')'
    return ('@' if s.kind == 'hat' else '') + s.name + '(' + ', '.join((k + '=' + fmt(x) for k, x in zip(s.args, v.a))) + ')'


def render(nodes):

    def lines(n, depth):
        pad = '  ' * depth
        s = pad + fmt(n)
        if n.raw is not None or (n.op != 'def' and (n.op not in OPS or OPS[n.op].kind not in ('hat', 'block'))):
            return s + ';\n'
        s += ' {\n' + ''.join((lines(b, depth + 1) for b in n.body)) + pad + '}'
        if n.op == 'control_if_else':
            s += ' else {\n' + ''.join((lines(b, depth + 1) for b in n.alt)) + pad + '}'
        return s + '\n'
    return '\n'.join(('@pos(%d, %d)\n' % n.pos + lines(n, 0) for n in nodes))


def diff(before, after, cp):

    def rows(nodes):
        out = []

        def visit(n, path):
            if not isinstance(n, Node) or n.op in ('ref', 'id'):
                return
            spec = OPS.get(n.op)
            args = n.raw if n.raw is not None else {k: v.a[-1] if isinstance(v, Node) and v.op in ('ref', 'id') else fmt(v) if isinstance(v, Node) else v for k, v in zip(spec.args if spec else map(str, range(len(n.a))), n.a)}
            entry = dict(block_id='blk_' + sha(path.encode())[:12], opcode=spec.name if spec else n.op, args=args)
            if '/' not in path:
                entry['pos'] = dict(zip(('x', 'y'), n.pos))
            out.append(entry)
            for k, branch in enumerate((n.a, n.body, n.alt)):
                for i, c in enumerate(branch):
                    visit(c, f'{path}/{k}:{i}')
        for i, n in enumerate(nodes):
            visit(n, str(i))
        return out
    a, b = (rows(before), rows(after))
    r = dict(base_checkpoint=cp, added=[], deleted=[], modified=[])

    def key(row):
        return row['opcode']
    for tag, i, j, k, l in difflib.SequenceMatcher(None, list(map(key, a)), list(map(key, b)), autojunk=False).get_opcodes():
        if tag != 'equal':
            r['deleted'] += a[i:j]
            r['added'] += b[k:l]
            continue
        for x, y in zip(a[i:j], b[k:l]):
            if x['args'] != y['args'] or x.get('pos') != y.get('pos'):
                item = dict(y, before=x['args'], after=y['args'], block_id=x['block_id'])
                del item['args']
                r['modified'].append(item)
    return r
