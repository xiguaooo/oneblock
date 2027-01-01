'Transport-independent protocol, transaction coordinator and VM lifecycle.'
import base64, collections, concurrent.futures, contextlib, hashlib, hmac, math, re, threading, time, logging
import os, json
from pathlib import Path
from datetime import datetime
from .common import Error, atomic, canonical, dump, load, require, safe, save, sha, uid, utc
from .project import ASSET, asset_meta, namecheck, sprite_names, target, put_sprite, to_sb3, layout
from .ir import parse, blocks, Node, fmt, diff, render
from .ops import OPS
from .compiler import Builder, Report, program
from .runtime import World
IMPLEMENTATION = dict(name='oneblock-full', version='1.0.0', mode='headless')
VERSION = dict(protocol_version='1.0.0', implementation=IMPLEMENTATION)
CAPS = ['project.git_layout', 'script.scratch_ir', 'diff.visual_blocks', 'checkpoint.rollback', 'completion.ghost_blocks']
SCOPES = {}
for scope, names in {'read': 'get_status get_version event.subscribe project.get_meta project.get_tree sprite.list asset.list script.get_ir script.validate_ir checkpoint.list vm.get_variables vm.get_state', 'write': 'project.open project.export_sb3 sprite.create sprite.delete script.apply_ir checkpoint.create checkpoint.rollback', 'diff': 'diff.preview checkpoint.rollback completion.suggest_ghost', 'execute': 'vm.start vm.stop vm.broadcast', 'native': ''}.items():
    for name in names.split():
        SCOPES.setdefault(name, set()).add(scope)
EVENTS = 'meta.connected meta.heartbeat meta.disconnected project.opened project.changed project.saved diff.ready diff.applied diff.rejected vm.started vm.stopped vm.variable_changed vm.error approval.requested approval.resolved'.split()


def envelope(code=0, data=None, echo='', message=None):
    status = {0: 'ok', 1: 'async'}.get(code, 'failed')
    return dict(status=status, retcode=code, data=data, echo=echo, message=message or status)


def fail(e, echo=''):
    if isinstance(e, Error):
        return envelope(e.code, e.data, echo, str(e))
    if isinstance(e, (OSError, UnicodeError, json.JSONDecodeError)):
        return envelope(5003, None, echo, 'workspace I/O error')
    return envelope(6004, None, echo, 'internal error: ' + type(e).__name__)


def string(p, k):
    v = p.get(k)
    require(isinstance(v, str), 3002, 'expected string ' + k)
    return v


def flag(p, k, default=False):
    v = p.get(k, default)
    require(type(v) == bool)
    return v


def clean(v):
    if isinstance(v, float) and (not math.isfinite(v)):
        return None
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [clean(x) for x in v]
    return v


class Vault:

    def __init__(self, config):
        self.origins = set(config.get('allowed_origins', []))
        self.tokens = []
        for t in config['tokens']:
            require(t['token'] and set(t['scopes']) <= set('read write execute diff native'.split()))
            digest = sha(t['token'].encode())
            expiry = t.get('expires_at')
            if isinstance(expiry, str):
                expiry = datetime.fromisoformat(expiry.replace('Z', '+00:00')).timestamp()
            self.tokens.append((digest, dict(id=t.get('id', digest[:12]), subject=t.get('subject', digest), scopes=set(t['scopes']), expires=expiry, revoked=t.get('revoked', False))))

    def auth(self, header, origin):
        require(origin is None or origin in self.origins, 2006, 'origin not allowed')
        require(header and header.startswith('Bearer '), 2001, 'bearer required')
        digest = sha(header[7:].encode())
        for key, user in self.tokens:
            if hmac.compare_digest(key, digest):
                self.check(user)
                return user
        raise Error(2001, 'unauthorized')

    @staticmethod
    def check(user):
        require(not user['revoked'] and (user['expires'] is None or user['expires'] > time.time()), 2002, 'token expired')


def snapshot(root):
    files = {'project.json': safe(root, 'project.json').read_bytes()}
    for d in ('sprites', 'assets'):
        folder = safe(root, d)
        for entry in folder.rglob('*'):
            rel = entry.relative_to(root).as_posix()
            p = safe(root, rel)
            if p.is_file():
                files[rel] = p.read_bytes()
    return files


def manifest(files):
    return [dict(path=k, sha256=sha(v), size_bytes=len(v)) for k, v in sorted(files.items())]


def tree(files):
    return sha(canonical(manifest(files)))


def restore(root, files):
    require('project.json' in files, 5004, 'invalid snapshot')
    live = snapshot(root)
    for k in files:
        require(k == 'project.json' or k.startswith(('assets/', 'sprites/')), 2005)
        safe(root, k)
    for k, v in files.items():
        if live.get(k) != v:
            atomic(safe(root, k), v)
    for k in live.keys() - files.keys():
        safe(root, k).unlink()
    for p in sorted(safe(root, 'sprites').rglob('*'), reverse=True):
        if p.is_dir() and (not any(p.iterdir())):
            p.rmdir()


class Host:

    def __init__(self, root, config, base=None):
        self.base = Path(base or root).resolve()
        self.root = None
        self.vault = Vault(config)
        self.self_id = uid()
        self.born = time.monotonic()
        self.guard = threading.RLock()
        self.writer = threading.Lock()
        self.vmguard = threading.RLock()
        self.protected = False
        self.cache = {}
        self.sessions = set()
        self.pending = {}
        self.gates = set(config.get('approval_actions', []))
        self.timeout = config.get('approval_timeout_ms', 60000)
        self.console = config.get('console', False)
        self.rate = config.get('rate_limit', 0)
        self.hits = collections.defaultdict(collections.deque)
        self.pool = concurrent.futures.ThreadPoolExecutor(2, thread_name_prefix='ghost')
        self.slots = threading.BoundedSemaphore(8)
        self.vm = None
        self.running = False
        self.stop_event = threading.Event()
        if root:
            self.open(Path(root).resolve())
        self.worker = threading.Thread(target=self.clock, daemon=True)
        self.worker.start()

    def close(self):
        self.stop_event.set()
        self.worker.join(timeout=2)
        for conn in self.clients():
            conn.close(1001, 'host shutdown')
        self.pool.shutdown(cancel_futures=True)

    def clients(self):
        with self.guard:
            return list(self.sessions)

    def emit(self, kind, data, subject=None):
        for c in self.clients():
            if subject is None or c.user['subject'] == subject:
                c.event(kind, clean(data))

    def clock(self):
        while not self.stop_event.wait(1 / 30):
            if self.running:
                with self.vmguard:
                    if self.running:
                        try:
                            self.vm.tick()
                            if self.vm.halted:
                                self.stop('stop all')
                        except Exception as e:
                            self.emit('vm.error', dict(sprite='', opcode='scheduler', message=str(e)))
                            self.stop('error')
            now = time.monotonic()
            with self.guard:
                expired = [k for k, v in self.pending.items() if now >= v[0]]
            for k in expired:
                self.resolve(k, 'expired')

    def machine(self, root):
        r = Report()
        prog = program(root, r)
        require(r.result()['can_emit_output'], 6002, 'blocked VM operation')
        return World(prog, self.emit, None)

    def open(self, path):
        require(path.is_relative_to(self.base), 2005)
        require(safe(path, 'project.json').is_file(), 5003, 'missing project')
        meta = load(safe(path, 'project.json'))
        vm = self.machine(path)
        layout(path)
        h = tree(snapshot(path))
        with self.vmguard:
            if self.running:
                self.stop('project opened')
            self.root = path
            self.vm = vm
        info = dict(name=meta.get('name', path.name), root_path=str(path), tree_sha256=h, opened_at=utc())
        self.emit('project.opened', info)
        return info

    def stop(self, reason):
        self.running = False
        self.vm.jobs.clear()
        self.vm.sounds.clear()
        self.emit('vm.stopped', dict(reason=reason))

    def meta(self):
        return load(safe(self.root, 'project.json'))

    def sprite(self, name):
        d = safe(self.root, 'sprites', namecheck(name))
        require(d.is_dir(), 3004, 'sprite not found')
        return d

    def read(self, name):
        b = safe(self.sprite(name), 'code.scratchdsl').read_bytes()
        return dict(sprite=name, ir=b.decode(), sha256=sha(b))

    def assets(self):
        return [asset_meta(safe(self.root, 'assets', p.name)) for p in sorted(safe(self.root, 'assets').iterdir()) if ASSET.fullmatch(p.name)]

    def asset(self, user, key, data=None):
        writing = data is not None
        require(('write' if writing else 'read') in user['scopes'], 2003)
        require(self.root, 3003)
        if writing:
            key = hashlib.md5(data).hexdigest() + '.' + key.lower()
        require(ASSET.fullmatch(key), 2005, 'invalid asset')
        path = safe(self.root, 'assets', key)
        if not writing:
            require(path.is_file(), 3006)
            return (asset_meta(path), path.read_bytes())
        with self.exclusive():
            path = safe(self.root, 'assets', key)
            atomic(path, data)
            m = asset_meta(path)
            self.emit('project.changed', dict(sprite='', sha256=m['sha256']))
            return m

    @contextlib.contextmanager
    def exclusive(self):
        require(not self.protected and self.writer.acquire(False), 5001, 'workspace locked')
        try:
            if self.root is None or os.name != 'posix':
                yield
            else:
                import fcntl
                with safe(self.root, '.oneblock/lock').open('a+b') as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        raise Error(5001, 'workspace locked by another host')
                    yield
        finally:
            self.writer.release()

    @contextlib.contextmanager
    def transaction(self, keep_values=True):
        with self.vmguard:
            prev = snapshot(self.root)
            old = self.vm
            try:
                yield
                replacement = self.machine(self.root)
                if self.running:
                    replacement.turbo = old.turbo
                    for actor in replacement.actors:
                        previous = old.find(actor.name) if keep_values else None
                        if previous:
                            actor.variables.update(previous.variables)
                            actor.lists.update(previous.lists)
                    replacement.start()
                self.vm = replacement
            except Exception:
                self.vm = old
                try:
                    restore(self.root, prev)
                except Exception:
                    self.protected = True
                    raise Error(5005, 'recovery failed; read only')
                raise

    def cp_path(self, cid):
        namecheck(cid)
        require(re.fullmatch('cp_\\d{4,}', cid), 3005, 'unknown checkpoint')
        return safe(self.root, '.oneblock/checkpoints', cid + '.json')

    def checkpoints(self):
        folder = safe(self.root, '.oneblock/checkpoints')
        return [load(self.cp_path(p.stem))['meta'] for p in sorted(folder.glob('cp_*.json'))]

    def checkpoint(self, label):
        try:
            files = snapshot(self.root)
            num = max([int(x['checkpoint_id'][3:]) for x in self.checkpoints()] + [0]) + 1
            cid = f'cp_{num:04d}'
            info = dict(checkpoint_id=cid, label=label, tree_sha256=tree(files), created_at=utc())
            save(self.cp_path(cid), dict(meta=info, files={k: base64.b64encode(v).decode() for k, v in files.items()}))
            return info
        except Error:
            raise
        except Exception:
            raise Error(5004, 'checkpoint failed')

    def resolve(self, aid, decision):
        require(decision in ('approved', 'rejected', 'expired'))
        with self.guard:
            item = self.pending.pop(aid, None)
        if not item:
            return False
        deadline, user, req, root = item
        echo = req['echo']
        a = req['action']
        p = req['params']
        if time.monotonic() >= deadline:
            decision = 'expired'
        try:
            require(decision == 'approved', 2004, 'approval rejected')
            self.vault.check(user)
            require(root == self.root, 5002, 'project changed')
            result = envelope(data=self.dispatch(a, p, user, None, None), echo=echo)
        except Exception as e:
            result = fail(e, echo)
            if a == 'script.apply_ir':
                self.emit('diff.rejected', dict(sprite=p.get('sprite', ''), reason=decision))
        self.emit('approval.resolved', dict(approval_id=aid, decision=decision, echo=echo, retcode=result['retcode']), user['subject'])
        return result

    def limit(self, user):
        if not self.rate:
            return
        now = time.monotonic()
        with self.guard:
            q = self.hits[user['subject']]
            while q and q[0] < now - 1:
                q.popleft()
            require(len(q) < self.rate, 1006, 'rate limited')
            q.append(now)

    def request(self, body, user, url=None, conn=None, cancel=None):
        echo = ''
        reservation = None
        action = ''
        key = None
        try:
            try:
                req = json.loads(body.decode('utf-8'), parse_constant=lambda _: require(False, 1001))
                dump(req).encode()
            except (ValueError, RecursionError, UnicodeError):
                raise Error(1001, 'invalid JSON')
            require(isinstance(req, dict) and type(req.get('echo')) in (str, int), 1002, 'invalid envelope')
            echo = req['echo']
            action = req.get('action')
            p = req.get('params')
            key = req.get('idempotency_key')
            require(isinstance(action, str) and isinstance(p, dict) and ('idempotency_key' not in req or isinstance(key, str)), 1002, 'invalid envelope')
            require(url is None or (url == action and '%' not in url), 1003, 'action mismatch')
            require(action in SCOPES, 3001, 'unknown action')
            self.vault.check(user)
            require(SCOPES[action] <= user['scopes'], 2003, 'forbidden scope')
            self.limit(user)
            if key is not None:
                now = time.monotonic()
                digest = sha(canonical([action, p]))
                identity = (user['subject'], key)
                with self.guard:
                    self.cache = {k: v for k, v in self.cache.items() if v[0] > now or not v[2].done()}
                    existing = self.cache.get(identity)
                    if existing:
                        require(existing[1] == digest, 1007, 'idempotency conflict')
                    else:
                        reservation = concurrent.futures.Future()
                        self.cache[identity] = [now + 300, digest, reservation]
                if existing:
                    return existing[2].result()
            require(self.root or action in ('get_status', 'get_version', 'project.open', 'event.subscribe'), 3003, 'project not open')
            if action in self.gates:
                aid = 'apr_' + uid()
                info = dict(approval_id=aid, echo=echo, action=action, reason='Local approval: ' + action, timeout_ms=self.timeout)
                with self.guard:
                    self.pending[aid] = (time.monotonic() + self.timeout / 1000, user, req, self.root)
                if self.console:
                    print('approval:', dump(info), flush=True)
                self.emit('approval.requested', info, user['subject'])
                result = envelope(1, dict(approval_id=aid), echo)
            else:
                result = envelope(0, clean(self.dispatch(action, p, user, conn, cancel)), echo)
        except Exception as e:
            result = fail(e, echo)
        if reservation:
            with self.guard:
                self.cache[identity][0] = time.monotonic() + 300
            reservation.set_result(result)
        logging.info('%s', dump(dict(time=utc(), self_id=self.self_id, token_id=user['id'], scopes=sorted(user['scopes']), action=action if isinstance(action, str) and action in SCOPES else 'unknown', retcode=result['retcode'], idempotency_key=key)))
        return result

    def dispatch(self, a, p, user, conn, cancel):
        if a == 'get_status':
            return dict(ready=True, project_open=bool(self.root), vm_running=self.running, locked=self.writer.locked() or self.protected, active_project=self.meta().get('name') if self.root else None)
        if a == 'get_version':
            return VERSION
        if a == 'event.subscribe':
            types = p.get('types')
            watch = p.get('watch_variables', [])
            require(isinstance(types, list) and all((isinstance(t, str) and (t in EVENTS or t in {e.split('.')[0] + '.*' for e in EVENTS}) for t in types)))
            require(isinstance(watch, list) and all((isinstance(v, str) for v in watch)))
            for c in [conn] if conn else self.clients():
                if c.user['subject'] == user['subject']:
                    c.filters = (set(types), set(watch))
            return dict(subscribed=types, watch_variables=watch)
        if 'write' in SCOPES[a]:
            with self.exclusive():
                return self.write(a, p)
        if a == 'completion.suggest_ghost':
            require(self.slots.acquire(False), 1006, 'completion pool full')
            try:
                return self.pool.submit(self.ghost, p, cancel).result()
            finally:
                self.slots.release()
        if a in ('project.get_meta', 'sprite.list'):
            sprites = [dict(name=n, is_stage=bool((lambda t: t.get('isStage', t.get('is_stage')))(load(safe(self.sprite(n), 'sprite.json')))), sha256=self.read(n)['sha256']) for n in sprite_names(self.root)]
            if a == 'sprite.list':
                return dict(sprites=sprites)
            m = self.meta()
            return dict(schema_version=m.get('schema_version', '1.0.0'), name=m.get('name', self.root.name), root_path=str(self.root), tree_sha256=tree(snapshot(self.root)), sprites=sprites, extensions=m.get('extensions', []))
        if a == 'project.get_tree':
            return dict(files=manifest(snapshot(self.root)))
        if a == 'asset.list':
            return dict(assets=self.assets())
        if a == 'script.get_ir':
            return self.read(string(p, 'sprite'))
        if a == 'script.validate_ir':
            d = self.sprite(string(p, 'sprite'))
            ns = parse(string(p, 'ir'), self.meta().get('extensions', []))
            report = Report()
            Builder(load(safe(d, 'sprite.json')), report).build(ns)
            return dict(valid=True, blocks_count=len(blocks(ns)), warnings=report.diags)
        if a == 'diff.preview':
            name = string(p, 'sprite')
            old = self.read(name)
            ext = self.meta().get('extensions', [])
            cps = self.checkpoints()
            cp = cps[-1]['checkpoint_id'] if cps else None
            r = diff(parse(old['ir'], ext, False), parse(string(p, 'proposed_ir'), ext), cp)
            self.emit('diff.ready', dict(sprite=name, base_checkpoint=cp, **{k + '_count': len(r[k]) for k in ('added', 'deleted', 'modified')}))
            return r
        if a == 'checkpoint.list':
            return dict(checkpoints=self.checkpoints())
        with self.vmguard:
            if a == 'vm.start':
                turbo = flag(p, 'turbo_mode')
                vm = self.machine(self.root)
                vm.turbo = turbo
                vm.start()
                self.vm = vm
                self.running = True
                self.emit('vm.started', dict(turbo_mode=turbo, started_at=utc()))
                return dict(running=True, turbo_mode=turbo)
            if a == 'vm.stop':
                self.stop('requested')
                return dict(running=False)
            if a == 'vm.broadcast':
                msg = string(p, 'message')
                require(msg)
                require(self.running, 6001, 'VM stopped')
                self.vm.broadcast(msg)
                return dict(broadcast=True, message=msg)
            if a == 'vm.get_state':
                return dict(running=self.running, turbo_mode=self.vm.turbo, fps=30, active_threads=len(self.vm.jobs))
            if a == 'vm.get_variables':
                t = self.vm.stage
                if 'sprite' in p:
                    t = self.vm.find(string(p, 'sprite'))
                    require(t, 3004)
                return dict(variables=dict(t.variables), lists={k: list(v) for k, v in t.lists.items()})
        raise Error(3001)

    def write(self, a, p):
        if a == 'project.open':
            return self.open(safe(self.base, string(p, 'path')))
        if a == 'project.export_sb3':
            file = p.get('output_path', 'export.sb3')
            dest = safe(self.root, file)
            require(dest.suffix == '.sb3' and dest.relative_to(self.root).parts[0] not in ('sprites', 'assets', '.oneblock'), 2005, 'invalid output path')
            result = to_sb3(self.root, dest)
            self.emit('project.saved', dict(path=file, sha256=result['sha256']))
            return dict(sb3_path=file, **result)
        if a == 'checkpoint.create':
            return self.checkpoint(string(p, 'label') if 'label' in p else '')
        if a == 'checkpoint.rollback':
            cid = string(p, 'checkpoint_id')
            path = self.cp_path(cid)
            require(path.is_file(), 3005, 'unknown checkpoint')
            obj = load(path)
            files = {k: base64.b64decode(v, validate=True) for k, v in obj['files'].items()}
            digest = tree(files)
            require(obj['meta']['tree_sha256'] == digest, 5004, 'corrupt snapshot')
            with self.transaction(keep_values=False):
                restore(self.root, files)
            self.emit('project.changed', dict(sprite='', sha256=digest, checkpoint_id=cid))
            return dict(checkpoint_id=cid, tree_sha256=digest)
        if a == 'script.apply_ir':
            name = string(p, 'sprite')
            ir = string(p, 'ir')
            base = string(p, 'base_sha256')
            current = self.read(name)
            if base != current['sha256']:
                raise Error(5002, 'base_sha256 mismatch', dict(sprite=name, expected_sha256=base, actual_sha256=current['sha256']))
            parse(ir, self.meta().get('extensions', []))
            cid = self.checkpoint('before apply ' + name)['checkpoint_id'] if flag(p, 'create_checkpoint', True) else None
            with self.transaction():
                path = safe(self.sprite(name), 'code.scratchdsl')
                require(sha(path.read_bytes()) == base, 5002, 'version conflict')
                atomic(path, ir.encode())
            r = dict(sprite=name, sha256=sha(ir.encode()), checkpoint_id=cid)
            self.emit('diff.applied', r)
            self.emit('project.changed', r)
            return r
        name = namecheck(string(p, 'name'))
        m = self.meta()
        names = sprite_names(self.root)
        d = safe(self.root, 'sprites', name)
        if a == 'sprite.create':
            require(not d.exists())
            t = target(name)
            t['layerOrder'] = len(names)
            if 'costume_md5' in p:
                md5 = string(p, 'costume_md5')
                asset = next((v for v in self.assets() if v['md5'] == md5 and v['mime_type'].startswith('image/')), None)
                require(asset, 3006, 'missing costume')
                t['costumes'] = [dict(name='costume1', assetId=md5, dataFormat=asset['ext'], md5ext=asset['path'][7:], bitmapResolution=1)]
            with self.transaction():
                put_sprite(self.root, t, '')
                m['sprites'] = names + [name]
                save(safe(self.root, 'project.json'), m)
            digest = sha(b'')
            result = dict(name=name, path='sprites/' + name, sha256=digest)
        else:
            info = load(safe(self.sprite(name), 'sprite.json'))
            require(not info.get('isStage', info.get('is_stage')), 3002, 'cannot delete stage')
            with self.transaction():
                for k in ('code.scratchdsl', 'sprite.json'):
                    safe(d, k).unlink()
                d.rmdir()
                m['sprites'] = [n for n in names if n != name]
                save(safe(self.root, 'project.json'), m)
            digest = tree(snapshot(self.root))
            result = dict(name=name, deleted=True)
        self.emit('project.changed', dict(sprite=name, sha256=digest))
        return result

    def ghost(self, p, cancel):
        start = time.perf_counter()
        name = string(p, 'sprite')
        self.sprite(name)
        prefix = string(p, 'prefix_ir')
        suffix = string(p, 'suffix_ir')
        limit = p.get('max_blocks', 1)
        require(type(limit) == int and 1 <= limit <= 32)

        def check():
            require(not (cancel and cancel()), 6003, 'completion cancelled')
        check()
        ext = self.meta().get('extensions', [])
        context = prefix + suffix
        try:
            ns = parse(context, ext)
        except Error:
            ns = []
        check()
        near = [b for b in blocks(ns) if b.op in OPS and OPS[b.op].kind == 'cmd' and (b.raw is None)]
        if near:
            before = [n for n in near if n.line <= prefix.count('\n') + 1]
            n = before[-1] if before else near[0]
            opposite = {'motion_turnleft': 'motion_turnright', 'motion_turnright': 'motion_turnleft', 'looks_hide': 'looks_show', 'looks_show': 'looks_hide', 'pen_penDown': 'pen_penUp', 'pen_penUp': 'pen_penDown', 'data_setvariableto': 'data_changevariableby'}
            candidate = Node(opposite.get(n.op, n.op), list(n.a))
            if n.op in ('motion_movesteps', 'motion_changexby', 'motion_changeyby') and isinstance(n.a[0], (int, float)):
                candidate.a[0] = -n.a[0]
            if n.op == 'data_setvariableto':
                candidate.a[1] = 1
        else:
            vars = re.findall('(?:var\\s+|#VARIABLE:")(\\w+)', context)
            candidate = Node('data_changevariableby', [Node('ref', ['VARIABLE', vars[-1]]), 1]) if vars else Node('looks_say', [name])
        text = fmt(candidate) + ';\n'
        complete = not prefix.strip() and (not suffix.strip())
        if complete:
            text = render([Node('event_whenflagclicked', body=[candidate])])
        try:
            parse(prefix + text + suffix, ext)
        except Error:
            text = render([Node('event_whenflagclicked', body=[candidate])])
            parse(text, ext)
        check()
        return dict(ir_snippet=text, confidence=0.85 if near else 0.5, latency_ms=round((time.perf_counter() - start) * 1000, 3))
