'Black-box C-01..C-14 port of docs/dev/conformance.md, plus integration checks.'
import base64, hashlib, http.client, json, os, socket, struct, tempfile, threading, time, unittest, zipfile
from pathlib import Path
from ob.project import init
from ob.common import load, save, sha, Error
from ob.server import Server, Host, BASE, reverse
from ob.host import SCOPES


class WS:

    def __init__(self, port, token='all', origin=None):
        self.s = socket.create_connection(('127.0.0.1', port), timeout=5)
        self.f = self.s.makefile('rb')
        self.seq = 0
        self.events = []
        key = base64.b64encode(os.urandom(16)).decode()
        headers = f'GET {BASE}ws HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n'
        if token:
            headers += 'Authorization: Bearer ' + token + '\r\n'
        if origin:
            headers += 'Origin: ' + origin + '\r\n'
        self.s.sendall((headers + '\r\n').encode())
        assert b'101' in self.f.readline()
        h = http.client.parse_headers(self.f)
        assert h['Sec-WebSocket-Accept'] == base64.b64encode(hashlib.sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()

    def read(self):
        op, n = self.f.read(2)
        assert not n & 128
        if n >= 126:
            n = int.from_bytes(self.f.read(2 if n == 126 else 8), 'big')
        b = self.f.read(n)
        if op == 136:
            return int.from_bytes(b[:2], 'big')
        if op == 138:
            return b
        assert op == 129
        m = json.loads(b)
        if 'type' in m:
            assert m['seq'] == self.seq + 1 and m['event_id'].startswith('evt_') and m['time'].endswith('Z')
            self.seq += 1
            self.events.append(m)
        return m

    def send(self, raw, op=129):
        n = len(raw)
        k = os.urandom(4)
        self.s.sendall(bytes([op]) + (bytes([128 + n]) if n < 126 else b'\xfe' + struct.pack('!H', n)) + k + bytes((x ^ k[i % 4] for i, x in enumerate(raw))))

    def call(self, a, p):
        raw = json.dumps(dict(action=a, params=p, echo=73)).encode()
        self.send(raw[:20], 1)
        self.send(raw[20:], 128)
        while True:
            m = self.read()
            if 'status' in m:
                assert m['echo'] == 73
                return m

    def event(self, k):
        for _ in range(30):
            msg = self.read()
            if msg['type'] == k:
                return msg['data']
        raise AssertionError('missing ' + k)

    def close(self):
        try:
            self.send(b'\x03\xe8', 136)
        except OSError:
            pass
        self.f.close()
        self.s.close()


class Protocol(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        cls.root = Path(cls.tmp.name) / 'demo'
        init(cls.root)
        cls.h = Host(cls.root, dict(tokens=[dict(token='all', scopes=['read', 'write', 'diff', 'execute']), dict(token='expired', scopes=['read'], expires_at=1)] + [dict(token=k, scopes=[k]) for k in ('read', 'write', 'diff', 'execute', 'native')], allowed_origins=['http://localhost:4333']), cls.root.parent)
        cls.server = Server(cls.h, 0)
        cls.port = cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.seen = set()
        print(f'loopback HTTP+WS 127.0.0.1:{cls.port}', flush=True)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.h.close()
        cls.server.server_close()
        cls.tmp.cleanup()

    def raw(self, path, data=b'', token='all', headers=None, method='POST'):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        h = {'Content-Type': 'application/json'}
        if token:
            h['Authorization'] = 'Bearer ' + token
        h.update(headers or {})
        c.request(method, BASE + path, data, h)
        r = c.getresponse()
        b = r.read()
        c.close()
        return (r, json.loads(b) if b and 'application/json' in r.getheader('Content-Type', '') else b)

    def call(self, a, p=None, expected=0, token='all', echo=1, key=None, path=None, headers=None):
        req = dict(action=a, params={} if p is None else p, echo=echo)
        if key is not None:
            req['idempotency_key'] = key
        r, res = self.raw(path or a, json.dumps(req).encode(), token, headers)
        self.assertEqual(res['retcode'], expected, (a, res))
        self.assertEqual(res['status'], {0: 'ok', 1: 'async'}.get(expected, 'failed'))
        if expected == 0:
            self.seen.add(a)
        if expected == 2006:
            self.assertEqual(r.status, 403)
        return res

    def ws(self, *args):
        w = WS(self.port, *args)
        self.addCleanup(w.close)
        return w

    def ir(self):
        return self.call('script.get_ir', dict(sprite='Hero'))['data']

    def apply(self, ir, **kwargs):
        return self.call('script.apply_ir', dict(sprite='Hero', ir=ir, base_sha256=self.ir()['sha256']), **kwargs)

    def test_c01_connected(self):
        w = self.ws()
        msg = w.read()
        self.assertEqual((msg['type'], msg['seq']), ('meta.connected', 1))
        d = msg['data']
        self.assertEqual(d['heartbeat_interval_ms'], 30000)
        self.assertIsInstance(d['capabilities'], list)
        self.assertEqual(set(d['implementation']), {'name', 'mode', 'version'})
        self.assertEqual(d['protocol_version'], '1.0.0')

    def test_c02_auth(self):
        self.call('get_status', token=None, expected=2001)

    def test_c03_scopes(self):
        self.call('script.apply_ir', dict(sprite='Hero', ir='', base_sha256='0' * 64, create_checkpoint=False), 2003, 'read')

    def test_c04_origin(self):
        self.call('get_status', expected=2006, headers={'Origin': 'https://evil.invalid'})

    def test_c05_conflict(self):
        self.call('project.get_meta', key='idempotency')
        self.call('project.get_meta', dict(extra=True), 1007, key='idempotency')
        self.call('get_status', expected=1007, key='idempotency')

    def test_c06_mismatch(self):
        self.call('project.get_meta', path='get_status', expected=1003)
        self.call('project.get_meta', path='project%2Eget_meta', expected=1003)

    def test_c07_envelope(self):
        for body, code in [(b'{broken', 1001), (b'{"action":"get_status"}', 1002), (b'\xff', 1001), (b'{"action":"get_status","echo":true,"params":{}}', 1002)]:
            res = self.raw('get_status', body)[1]
            self.assertEqual((res['retcode'], res['echo']), (code, ''))

    def test_c08_syntax(self):
        self.call('script.validate_ir', dict(sprite='Hero', ir='@event.when_green_flag( {'), 4001)

    def test_c09_unknown(self):
        self.call('script.validate_ir', dict(sprite='Hero', ir='@event.when_green_flag(){unknown_cat.nonexistent_op();}'), 4002)

    def test_c10_optimistic(self):
        self.call('script.apply_ir', dict(sprite='Hero', ir=self.ir()['ir'], base_sha256='deadbeef' * 8, create_checkpoint=False), 5002)

    def test_c11_rollback(self):
        first = self.ir()
        cid = self.call('checkpoint.create', {'label': 'conformance'})['data']['checkpoint_id']
        src = '@pos(0, 0)\n@event.when_green_flag() {\n  motion.move_steps(steps=~15);\n}\n'
        d = self.call('diff.preview', dict(sprite='Hero', proposed_ir=src))['data']
        self.assertEqual(set(d), {'added', 'deleted', 'modified', 'base_checkpoint'})
        self.assertEqual(d['base_checkpoint'], cid)
        self.assertTrue(d['added'])
        self.call('script.apply_ir', dict(sprite='Hero', ir=src, base_sha256=first['sha256'], create_checkpoint=False))
        self.assertNotEqual(first['sha256'], self.ir()['sha256'])
        self.call('checkpoint.rollback', dict(checkpoint_id=cid))
        self.assertEqual(self.ir(), first)

    def test_c12_subscribe(self):
        self.call('event.subscribe', dict(types=['project.changed', 'vm.started', 'vm.stopped'], watch_variables=['score']))

    def test_c13_echo(self):
        for x in ['str-42', 42, 0, '42', 2 ** 60]:
            y = self.call('get_status', echo=x)['echo']
            self.assertEqual(x, y)
            self.assertIs(type(y), type(x))

    def test_c14_vm(self):
        self.assertTrue(self.call('vm.start', {'turbo_mode': True})['data']['turbo_mode'])
        self.assertFalse(self.call('vm.stop')['data']['running'])

    def test_d_assets_and_actions(self):
        w = self.ws()
        w.read()
        self.assertEqual(w.call('event.subscribe', dict(types=['project.*']))['retcode'], 0)
        self.call('project.open', {'path': 'demo'})
        w.event('project.opened')
        self.call('get_version')
        self.call('project.get_tree')
        self.call('checkpoint.list')
        self.call('sprite.list')
        svg = b'<svg width="12" height="12" xmlns="http://www.w3.org/2000/svg"><rect width="12" height="12" fill="#f09030"/></svg>'
        meta = self.raw('assets/upload', svg, headers={'Content-Type': 'image/svg+xml', 'X-File-Ext': 'svg'})[1]['data']
        self.assertEqual(meta['md5'], hashlib.md5(svg).hexdigest())
        self.assertEqual(self.raw(meta['path'], method='GET')[1], svg)
        multi = b'--BOUND\r\nContent-Disposition: form-data; name="file"; filename="pic.svg"\r\nContent-Type: image/svg+xml\r\n\r\n' + svg + b'\r\n--BOUND--\r\n'
        self.assertEqual(self.raw('assets/upload', multi, headers={'Content-Type': 'multipart/form-data; boundary=BOUND'})[1]['data'], meta)
        self.assertEqual(self.call('asset.list')['data']['assets'], [meta])
        self.call('sprite.create', dict(name='猫', costume_md5=meta['md5']))
        w.event('project.changed')
        r = self.call('project.export_sb3')['data']
        w.event('project.saved')
        file = self.root / r['sb3_path']
        self.assertEqual(sha(file.read_bytes()), r['sha256'])
        with zipfile.ZipFile(file) as z:
            self.assertEqual(z.read(meta['path'][7:]), svg)
        self.call('sprite.delete', dict(name='猫'))
        self.call('sprite.delete', dict(name='Stage'), 3002)

    def test_e_auth_paths_limits(self):
        for scope in ('read', 'write', 'execute', 'native', 'diff'):
            for a, need in SCOPES.items():
                if not need <= {scope}:
                    self.call(a, expected=2003, token=scope)
        for tok, origin, code in [(None, None, 4001), ('expired', None, 4002), ('all', 'http://localhost:43330', 4003)]:
            self.assertEqual(self.ws(tok, origin).read(), code)
        self.call('get_status', token='expired', expected=2002)
        self.call('event.subscribe', dict(types=['vm.*.x']), 3002)
        w = self.ws('read')
        w.read()
        self.assertEqual(w.call('vm.start', {})['retcode'], 2003)
        w.event('meta.disconnected')
        self.assertEqual(w.read(), 4003)
        r, _ = self.raw('get_status', method='OPTIONS', headers={'Origin': 'http://localhost:4333'})
        self.assertEqual((r.status, r.getheader('Access-Control-Allow-Origin')), (204, 'http://localhost:4333'))
        for name in ('../bad', '/tmp', 'a/b', 'bad\\name', 'a\x00b'):
            self.call('script.get_ir', {'sprite': name}, 2005)
        for path in ('assets/../project.json', 'assets/%2e%2e/a', 'assets/Fake.svg'):
            self.assertEqual(self.raw(path, method='GET')[1]['retcode'], 2005)
        self.call('project.export_sb3', {'output_path': '../x.sb3'}, 2005)
        self.call('checkpoint.rollback', dict(checkpoint_id='../evil'), 2005)
        link = self.root / 'sprites' / 'Link'
        link.symlink_to(self.root.parent, target_is_directory=True)
        try:
            self.call('script.get_ir', dict(sprite='Link'), 2005)
        finally:
            link.unlink()
        self.h.rate = 1
        self.h.hits.clear()
        try:
            self.call('get_status')
            r, d = self.raw('get_status', b'{"action":"get_status","echo":1,"params":{}}')
            self.assertEqual((r.status, d['retcode'], r.getheader('Retry-After')), (429, 1006, '1'))
        finally:
            self.h.rate = 0
        c = http.client.HTTPConnection('127.0.0.1', self.port)
        c.request('POST', BASE + 'get_status', headers={'Content-Length': str(16 * 1024 ** 2 + 1)})
        r = c.getresponse()
        self.assertEqual(json.loads(r.read())['retcode'], 1005)
        c.close()

    def test_f_idempotency_and_lock(self):
        req = dict(label='once')
        r = self.call('checkpoint.create', req, key='once')
        self.assertEqual(r, self.call('checkpoint.create', req, key='once', echo='new'))
        self.assertEqual(sum((cp['label'] == 'once' for cp in self.call('checkpoint.list')['data']['checkpoints'])), 1)
        with self.h.exclusive():
            self.call('checkpoint.create', expected=5001)
            self.assertTrue(self.call('get_status')['data']['locked'])
            for step in [17, 42]:
                start = '@event.when_green_flag() { motion.move_steps(~%d);\n' % step
                p = dict(sprite='Hero', prefix_ir=start, suffix_ir='}', max_blocks=1)
                g = self.call('completion.suggest_ghost', p, token='diff')['data']
                self.assertIn(str(-step), g['ir_snippet'])
                self.call('script.validate_ir', dict(sprite='Hero', ir=start + g['ir_snippet'] + '}'))

    def test_g_vm_events_and_diff(self):
        w = self.ws()
        w.read()
        w.send(b'hi', 137)
        self.assertEqual(w.read(), b'hi')
        w.call('event.subscribe', dict(types=['vm.*', 'diff.*'], watch_variables=['score']))
        src = '@event.when_green_flag(){var quiet=1;var score=7;} @event.when_broadcast_received(msg=#BROADCAST:"go"){data.change_variable_by("score",~5);}'
        self.apply(src)
        w.event('diff.applied')
        d = self.call('diff.preview', dict(sprite='Hero', proposed_ir=src.replace('~5', '~6')))['data']
        self.assertEqual(d['modified'][0]['after']['value'], 6)
        w.event('diff.ready')
        self.call('vm.start')
        w.event('vm.started')
        self.assertEqual(w.event('vm.variable_changed')['new_value'], 7)
        self.call('vm.broadcast', dict(message='go'))
        self.assertEqual(w.event('vm.variable_changed')['new_value'], 12)
        self.assertFalse(any((m['data'].get('variable') == 'quiet' for m in w.events)))
        self.assertEqual(self.call('vm.get_variables', dict(sprite='Hero'))['data']['variables']['score'], 12)
        self.assertTrue(self.call('vm.get_state')['data']['running'])
        self.apply(src.replace('=7', '=8'))
        self.assertEqual(w.event('vm.variable_changed')['new_value'], 8)
        self.call('vm.stop')
        w.event('vm.stopped')
        self.call('vm.broadcast', dict(message='go'), 6001)

    def test_h_approval(self):
        w = self.ws()
        w.read()
        w.call('event.subscribe', dict(types=['approval.*', 'diff.*']))
        self.h.gates = {'script.apply_ir'}
        old = self.ir()
        try:
            for which, echo in [('rejected', 43), ('expired', '43'), ('approved', 44)]:
                self.h.timeout = 150 if which == 'expired' else 30000
                r = self.apply('@event.when_green_flag(){looks.say("ok");}', expected=1, echo=echo)
                self.assertEqual(r['echo'], echo)
                p = w.event('approval.requested')
                self.assertEqual(p['echo'], echo)
                if which != 'expired':
                    self.h.resolve(p['approval_id'], which)
                if which != 'approved':
                    w.event('diff.rejected')
                    self.assertEqual(old, self.ir())
                m = w.event('approval.resolved')
                self.assertEqual((m['decision'], m['echo'], m['retcode']), (which, echo, 0 if which == 'approved' else 2004))
            self.assertNotEqual(old, self.ir())
        finally:
            self.h.gates.clear()

    def test_i_reload_rollback_and_error(self):
        path = self.root / 'project.json'
        meta = load(path)
        meta['extensions'] = ['native', 'ext']
        save(path, meta)
        self.call('vm.start')
        old = self.ir()
        vm = self.h.vm
        self.apply('@event.when_green_flag(){@raw("native_read",{});}', expected=6002)
        self.assertEqual(old, self.ir())
        self.assertIs(vm, self.h.vm)
        w = self.ws()
        w.read()
        w.call('event.subscribe', dict(types=['vm.error']))
        self.apply('@event.when_green_flag(){@raw("ext_unknown",{});}')
        self.assertEqual(w.event('vm.error')['opcode'], 'ext_unknown')
        self.call('vm.stop')
        self.apply(old['ir'])

    def test_j_reverse(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            listener.settimeout(3)
            port = listener.getsockname()[1]
            th = threading.Thread(target=reverse, args=(self.h, f'ws://127.0.0.1:{port}/reverse', 'all'), daemon=True)
            th.start()
            with listener.accept()[0] as c, c.makefile('rb') as f:
                self.assertIn(b'/reverse', f.readline())
                headers = http.client.parse_headers(f)
                self.assertEqual(headers['Authorization'], 'Bearer all')
                self.assertEqual(headers['X-OneBlock-Self-ID'], self.h.self_id)
                digest = base64.b64encode(hashlib.sha1((headers['Sec-WebSocket-Key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest())
                c.sendall(b'HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Accept: ' + digest + b'\r\n\r\n')
                op, n = f.read(2)
                self.assertTrue(n & 128)
                n = n & 127
                n = int.from_bytes(f.read(2), 'big') if n == 126 else n
                key = f.read(4)
                data = json.loads(bytes((x ^ key[i % 4] for i, x in enumerate(f.read(n)))))
                self.assertEqual(data['type'], 'meta.connected')
                c.sendall(b'\x88\x02' + struct.pack('!H', 4001))
                th.join(2)
                self.assertFalse(th.is_alive())

    def test_k_no_project(self):
        h = Host(None, dict(tokens=[dict(token='t', scopes=['read', 'write'])]), self.root.parent)
        try:
            user = h.vault.auth('Bearer t', None)

            def call(a, p={}):
                return h.request(json.dumps(dict(action=a, params=p, echo=1)).encode(), user)
            self.assertFalse(call('get_status')['data']['project_open'])
            self.assertEqual(call('asset.list')['retcode'], 3003)
            self.assertEqual(call('project.open', dict(path='demo'))['retcode'], 0)
        finally:
            h.close()

    def test_l_real_fs_failure_and_protection(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as d:
            root = Path(d)
            init(root)
            h = Host(root, dict(tokens=[]))
            try:
                with self.assertRaises(Error) as err:
                    # A real symlink and a malformed script prevent reload and recovery.
                    with h.exclusive(), h.transaction():
                        (root / 'assets/untrusted').symlink_to(root / 'project.json')
                        (root / 'sprites/Hero/code.scratchdsl').write_text('@broken')
                self.assertEqual(err.exception.code, 5005)
                self.assertTrue(h.protected)
                with self.assertRaises(Error) as locked:
                    with h.exclusive():
                        self.fail('protected workspace accepted a write')
                self.assertEqual(locked.exception.code, 5001)
            finally:
                h.close()

    def test_m_concurrent_idempotency(self):
        import concurrent.futures
        barrier = threading.Barrier(4)

        def submit(_):
            barrier.wait()
            return self.call('checkpoint.create', {'label': 'concurrent'}, key='parallel-write')
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(submit, range(4)))
        self.assertTrue(all((v == results[0] for v in results)))
        self.assertEqual(sum((c['label'] == 'concurrent' for c in self.call('checkpoint.list')['data']['checkpoints'])), 1)
        if os.name == 'posix':
            other = Host(self.root, dict(tokens=[]))
            try:
                with other.exclusive():
                    self.call('checkpoint.create', expected=5001)
            finally:
                other.close()

    def test_n_ghost_cancel_and_warnings(self):
        p = dict(sprite='Hero', prefix_ir='', suffix_ir='')
        u = self.h.vault.auth('Bearer all', None)
        req = json.dumps(dict(action='completion.suggest_ghost', params=p, echo='cancel')).encode()
        cancelled = threading.Event()
        cancelled.set()
        self.assertEqual(self.h.request(req, u, cancel=cancelled.is_set)['retcode'], 6003)
        meta = load(self.root / 'project.json')
        meta['extensions'] = ['native', 'ext']
        save(self.root / 'project.json', meta)
        for op, code in [('ext_blink', 4108), ('native_read', 4106)]:
            r = self.call('script.validate_ir', dict(sprite='Hero', ir='@event.when_green_flag(){@raw("' + op + '",{});}'))
            self.assertEqual(r['data']['warnings'][0]['code'], code)

    def test_z_all_actions(self):
        self.assertEqual(self.seen, set(SCOPES))
        self.assertEqual(len(self.seen), 24)
        print('24/24 actions successful over HTTP', flush=True)


class Heartbeat(unittest.TestCase):

    def test_real_30_second_heartbeat(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as d:
            init(Path(d))
            h = Host(Path(d), dict(tokens=[dict(token='all', scopes=['read'])]))
            s = Server(h, 0)
            t = threading.Thread(target=s.serve_forever, daemon=True)
            t.start()
            w = WS(s.server_port)
            try:
                w.s.settimeout(35)
                w.read()
                start = time.monotonic()
                data = w.event('meta.heartbeat')
                elapsed = time.monotonic() - start
                self.assertGreaterEqual(elapsed, 29.9)
                self.assertGreaterEqual(data['uptime_ms'], 30000)
                print(f'heartbeat after {elapsed:.2f}s', flush=True)
            finally:
                h.close()
                s.shutdown()
                s.server_close()
                w.close()
