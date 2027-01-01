import hashlib, json, os, re, tempfile, uuid
from pathlib import Path
from datetime import datetime, timezone


class Error(Exception):

    def __init__(self, code, message='', data=None):
        self.code, self.data = (code, data)
        super().__init__(message or str(code))


def require(test, code=3002, msg='invalid parameter'):
    if not test:
        raise Error(code, msg)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def uid():
    return uuid.uuid4().hex


def sha(b):
    return hashlib.sha256(b).hexdigest()


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def load(path):
    return json.loads(path.read_bytes().decode())


def save(path, obj):
    atomic(path, (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode())


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def namecheck(name):
    require(isinstance(name, str) and name)
    require(not re.search('[/\\\\:\\x00-\\x1f\\x7f]|\\.\\.', name) and name != '.', 2005, 'unsafe name')
    return name


def safe(root, *parts):
    root = Path(root)
    require(not root.is_symlink(), 2005, 'symlink')
    p = root.resolve()
    for part in parts:
        require(isinstance(part, str) and part)
        require(not part.startswith('/') and '..' not in part and (not re.search('[\\\\:\\x00-\\x1f\\x7f]', part)), 2005, 'unsafe path')
        for name in Path(part).parts:
            p = p / name
            require(not p.is_symlink(), 2005, 'symlink')
    require(p.resolve().is_relative_to(root.resolve()), 2005, 'outside workspace')
    return p
