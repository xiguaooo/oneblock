'Loopback HTTP and RFC6455 adapters. All filesystem work goes through Host.'
import argparse, base64, hashlib, http.client, logging, queue, random, select, socket, ssl, struct, sys, threading, time
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit
import os, json
from pathlib import Path
from .common import Error, dump, load, namecheck, require, uid, utc
from .host import Host, VERSION, CAPS, fail, envelope
BASE = '/oneblock/v1/'
MAX = 16 * 1024 ** 2
GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'


def accept(key):
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


def disconnected(sock):
    try:
        return bool(select.select([sock], [], [], 0)[0]) and (not sock.recv(1, socket.MSG_PEEK))
    except (OSError, ValueError):
        return True


def encode(payload, op=1, mask=False, fin=True):
    n = len(payload)
    m = 128 if mask else 0
    first = bytes([op | (128 if fin else 0)])
    if n < 126:
        head = bytes([n | m])
    elif n <= 65535:
        head = bytes([126 | m]) + struct.pack('!H', n)
    else:
        head = bytes([127 | m]) + struct.pack('!Q', n)
    if mask:
        key = os.urandom(4)
        head += key
        payload = bytes((c ^ key[i % 4] for i, c in enumerate(payload)))
    return first + head + payload


def frame(reader, masked):

    def read(n):
        b = reader.read(n)
        if len(b) != n:
            raise EOFError
        return b
    a, b = read(2)
    require(not a & 112 and bool(b & 128) == masked, 1002, 'frame flags')
    n = b & 127
    if n == 126:
        n = struct.unpack('!H', read(2))[0]
    elif n == 127:
        n = struct.unpack('!Q', read(8))[0]
    op = a & 15
    fin = bool(a & 128)
    require(op < 8 or (fin and n <= 125), 1002)
    require(n <= MAX, 1005)
    key = read(4) if masked else None
    data = read(n)
    if key:
        data = bytes((c ^ key[i % 4] for i, c in enumerate(data)))
    return (op, data, fin)


class Session:

    def __init__(self, host, user, sock, reader, reverse=False):
        self.host = host
        self.user = user
        self.sock = sock
        self.reader = reader
        self.reverse = reverse
        self.filters = ({'approval.*'}, set())
        self.seq = 0
        self.guard = threading.RLock()
        self.ended = threading.Event()
        self.out = queue.Queue(1024)
        self.code = 0
        self.heartbeat = time.monotonic() + 30

    def put(self, data, op=1):
        if self.ended.is_set():
            return
        try:
            self.out.put_nowait((op, data if isinstance(data, bytes) else dump(data).encode()))
        except queue.Full:
            self.ended.set()
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def event(self, kind, data):
        with self.guard:
            types, watch = self.filters
            if not kind.startswith('meta.') and kind not in types and (kind.split('.')[0] + '.*' not in types):
                return
            if kind == 'vm.variable_changed' and data['variable'] not in watch:
                return
            self.seq += 1
            self.put(dict(type=kind, data=data, seq=self.seq, event_id='evt_' + uid(), time=utc()))

    def close(self, code, reason):
        with self.guard:
            if self.ended.is_set():
                return
            self.event('meta.disconnected', dict(reason=reason, close_code=code))
            self.code = code
            self.put(struct.pack('!H', code) + reason.encode()[:120], 8)
            self.ended.set()

    def send(self):
        try:
            while True:
                now = time.monotonic()
                if not self.ended.is_set():
                    try:
                        self.host.vault.check(self.user)
                    except Error:
                        self.close(4002, 'expired')
                    if now >= self.heartbeat:
                        self.event('meta.heartbeat', dict(uptime_ms=int((now - self.host.born) * 1000), vm_running=self.host.running))
                        self.heartbeat = now + 30
                try:
                    op, data = self.out.get(timeout=0.25)
                except queue.Empty:
                    if self.ended.is_set():
                        break
                    continue
                self.sock.sendall(encode(data, op, self.reverse))
                if op == 8:
                    break
        except OSError:
            pass
        finally:
            self.ended.set()
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def run(self):
        self.event('meta.connected', dict(**VERSION, capabilities=CAPS, heartbeat_interval_ms=30000, scopes=sorted(self.user['scopes'])))
        with self.host.guard:
            self.host.sessions.add(self)
        thread = threading.Thread(target=self.send, daemon=True)
        thread.start()
        buf = None
        try:
            while not self.ended.is_set():
                op, data, fin = frame(self.reader, not self.reverse)
                if op == 8:
                    self.code = struct.unpack('!H', data[:2])[0] if len(data) >= 2 else 1000
                    self.put(data, 8)
                    break
                if op == 9:
                    self.put(data, 10)
                    continue
                if op == 10:
                    continue
                if op == 2:
                    self.close(1003, 'text only')
                    break
                require(op == 1 and buf is None or (op == 0 and buf is not None), 1002, 'fragment sequence')
                if op == 1:
                    buf = bytearray()
                buf.extend(data)
                require(len(buf) <= MAX, 1005, 'message too large')
                if not fin:
                    continue
                r = self.host.request(bytes(buf), self.user, conn=self, cancel=lambda: self.ended.is_set() or (not self.reverse and disconnected(self.sock)))
                buf = None
                self.put(r)
                if r['retcode'] in (2001, 2002, 2003, 2006):
                    self.close({2001: 4001, 2002: 4002}.get(r['retcode'], 4003), 'authorization denied')
        except Error as e:
            self.put(fail(e))
            self.close(1009 if e.code == 1005 else 1002, 'invalid frame')
        except (EOFError, OSError):
            pass
        finally:
            with self.host.guard:
                self.host.sessions.discard(self)
            self.ended.set()
            thread.join(timeout=2)
        return self.code


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    @property
    def host(self):
        return self.server.host

    def reply(self, data, status=200, mime='application/json; charset=utf-8'):
        buf = data if isinstance(data, bytes) else dump(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(buf)))
        origin = self.headers.get('Origin')
        if origin is not None and origin in self.host.vault.origins:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
            self.send_header('Access-Control-Allow-Headers', 'Authorization, Content-Type, X-OneBlock-Self-ID, X-File-Ext')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        if status == 429:
            self.send_header('Retry-After', '1')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(buf)

    def ws(self):
        key = self.headers.get('Sec-WebSocket-Key', '')
        require(self.headers.get('Upgrade', '').lower() == 'websocket' and self.headers.get('Sec-WebSocket-Version') == '13' and ('upgrade' in self.headers.get('Connection', '').lower()), 1002, 'invalid upgrade')
        try:
            require(len(base64.b64decode(key, validate=True)) == 16, 1002)
        except ValueError:
            raise Error(1002)
        proto = [x.strip() for x in self.headers.get('Sec-WebSocket-Protocol', '').split(',')]
        auth = self.headers.get('Authorization')
        selected = None
        if not auth and len(proto) == 2 and (proto[0].lower() == 'bearer'):
            auth = 'Bearer ' + proto[1]
            selected = proto[0]
        self.send_response(101)
        self.send_header('Upgrade', 'websocket')
        self.send_header('Connection', 'Upgrade')
        self.send_header('Sec-WebSocket-Accept', accept(key))
        if selected:
            self.send_header('Sec-WebSocket-Protocol', selected)
        self.end_headers()
        try:
            user = self.host.vault.auth(auth, self.headers.get('Origin'))
            require(user['scopes'], 2003)
        except Error as e:
            code = {2001: 4001, 2002: 4002}.get(e.code, 4003)
            self.connection.sendall(encode(struct.pack('!H', code), 8))
            return
        Session(self.host, user, self.connection, self.rfile).run()

    def upload(self, user, body):
        ext = self.headers.get('X-File-Ext', '')
        ct = self.headers.get('Content-Type', '')
        if ct.lower().startswith('multipart/form-data'):
            msg = BytesParser(policy=policy.default).parsebytes(b'Content-Type: ' + ct.encode() + b'\r\n\r\n' + body)
            part = next((part for part in msg.iter_parts() if part.get_param('name', header='content-disposition') == 'file'), None)
            require(part is not None)
            fn = namecheck(part.get_filename() or '')
            ext = fn.rsplit('.', 1)[-1]
            body = part.get_payload(decode=True)
        else:
            require(ext and ct)
        return self.host.asset(user, ext, body)

    def route(self):
        self.close_connection = True
        echo = ''
        body = b''
        try:
            path = self.path.split('?', 1)[0]
            require(path.startswith(BASE), 1004, 'unsupported version')
            action = path[len(BASE):]
            require(len(self.headers.get_all('Origin', [])) <= 1, 2006)
            require(len(self.headers.get_all('Authorization', [])) <= 1, 2001)
            if self.command == 'GET' and action == 'ws':
                return self.ws()
            origin = self.headers.get('Origin')
            if self.command == 'OPTIONS':
                require(origin is None or origin in self.host.vault.origins, 2006)
                return self.reply(b'', 204)
            if self.command == 'POST':
                require(not self.headers.get('Transfer-Encoding') and len(self.headers.get_all('Content-Length', [])) == 1, 1002)
                length = self.headers['Content-Length']
                require(length.isdigit() and len(length) < 12, 1002)
                n = int(length)
                require(n <= MAX, 1005, 'payload too large')
                body = self.rfile.read(n)
            user = self.host.vault.auth(self.headers.get('Authorization'), origin)
            require('..' not in unquote(action) and '\\' not in unquote(action) and ('\x00' not in unquote(action)), 2005)
            if self.command == 'GET':
                require(action.startswith('assets/'), 3001)
                m, data = self.host.asset(user, action[7:])
                return self.reply(data, mime=m['mime_type'])
            if action == 'assets/upload':
                return self.reply(envelope(data=self.upload(user, body)))
            r = self.host.request(body, user, url=action, cancel=lambda: disconnected(self.connection))
            self.reply(r, 429 if r['retcode'] == 1006 else 200)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:
            if body and (not self.path.endswith('/upload')):
                try:
                    v = json.loads(body).get('echo')
                    echo = v if type(v) in (str, int) else ''
                except Exception:
                    pass
            r = fail(e, echo)
            self.reply(r, {2001: 401, 2002: 401, 2003: 403, 2006: 403, 1005: 413}.get(r['retcode'], 400))
    do_OPTIONS = do_POST = do_GET = route


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, host, port=8765):
        self.host = host
        super().__init__(('127.0.0.1', port), Handler)


def reverse(host, url, token):
    """Opt-in only; trust and authorization bounded by a configured local token."""
    user = host.vault.auth('Bearer ' + token, None)
    u = urlsplit(url)
    require(u.scheme in ('ws', 'wss') and u.hostname and (not u.username))
    delay = 1
    while not host.stop_event.is_set():
        start = None
        try:
            with socket.create_connection((u.hostname, u.port or (443 if u.scheme == 'wss' else 80)), timeout=10) as raw:
                sock = ssl.create_default_context().wrap_socket(raw, server_hostname=u.hostname) if u.scheme == 'wss' else raw
                with sock, sock.makefile('rb') as reader:
                    key = base64.b64encode(os.urandom(16)).decode()
                    path = (u.path or '/') + ('?' + u.query if u.query else '')
                    req = f'GET {path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {key}\r\nAuthorization: Bearer {token}\r\nX-OneBlock-Self-ID: {host.self_id}\r\n\r\n'
                    sock.sendall(req.encode())
                    status = reader.readline(4096).split()
                    headers = http.client.parse_headers(reader)
                    if len(status) > 1 and status[1] in (b'401', b'403'):
                        return
                    require(len(status) > 1 and status[1] == b'101' and (headers.get('Sec-WebSocket-Accept') == accept(key)), 1002)
                    sock.settimeout(None)
                    start = time.monotonic()
                    code = Session(host, user, sock, reader, True).run()
                    if code in (4001, 4002, 4003):
                        return
        except (Error, OSError, http.client.HTTPException):
            pass
        if start and time.monotonic() - start >= 10:
            delay = 1
        host.stop_event.wait(random.uniform(0.8, 1.2) * delay)
        delay = min(60, delay * 2)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--workspace', type=Path)
    p.add_argument('--base', type=Path)
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--tokens', type=Path)
    p.add_argument('--audit', action='store_true')
    args = p.parse_args()
    if not args.workspace and (not args.base):
        p.error('specify --workspace or --base')
    if args.tokens:
        config = load(args.tokens)
    else:
        token = os.getenv('ONEBLOCK_TOKEN')
        if not token:
            p.error('provide ONEBLOCK_TOKEN or --tokens')
        config = dict(tokens=[dict(token=token, scopes=os.getenv('ONEBLOCK_SCOPES', 'read').split(','))])
    if args.audit:
        logging.basicConfig(level=logging.INFO)
    config['console'] = True
    h = Host(args.workspace, config, args.base)
    server = Server(h, args.port)
    if config.get('reverse_url'):
        threading.Thread(target=reverse, args=(h, config['reverse_url'], config['reverse_token']), daemon=True).start()
    if h.gates:

        def console():
            for line in sys.stdin:
                parts = line.split()
                if len(parts) == 2 and parts[0] in ('approved', 'rejected'):
                    print(h.resolve(parts[1], parts[0]), flush=True)
        threading.Thread(target=console, daemon=True).start()
    print('OneBlock listening on 127.0.0.1:%d' % server.server_port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        h.close()
        server.server_close()
if __name__ == '__main__':
    main()
