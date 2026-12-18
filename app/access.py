"""First-run setup and HTTP Basic auth for loopback deployments."""
import base64, hashlib, hmac, json, os, secrets, tempfile, threading

SETUP_TOKEN = secrets.token_hex(32)
_lock = threading.Lock()
_cache_key = secrets.token_bytes(32)
_cached = None

def derive(password, salt):
    return hashlib.scrypt(password, salt=salt, n=2**15, r=8, p=3, maxmem=64<<20)

def credentials(root):
    path = root/'admin-hash'
    if path.exists():
        version, salt, digest = path.read_text().strip().split(':')
        if version != 'v1' or len(salt)!=32 or len(digest)!=128:
            raise RuntimeError('Invalid admin-hash')
        return bytes.fromhex(salt), bytes.fromhex(digest)
    legacy = root/'admin-password'
    if legacy.exists():
        legacy.chmod(0o600)
        value = legacy.read_bytes().strip()
        if len(value)<16:
            raise RuntimeError('Invalid admin-password')
        return b'Basic '+base64.b64encode(b'admin:'+value)
    return None

def setup(handler, root):
    if handler.headers.get('X-Setup') != SETUP_TOKEN or handler.headers.get_content_type()!='application/json':
        return handler.send_error(403)
    try:
        size = int(handler.headers.get('Content-Length','0'))
        if not 0 < size <= 4096:
            raise ValueError
        data = json.loads(handler.rfile.read(size).decode())
        password = data['password']
        if (not isinstance(password,str) or password != data['confirm']
                or not 12 <= len(password) <= 128 or not password.isprintable()
                or password.strip()!=password):
            raise ValueError
        raw = password.encode()
    except (TypeError,KeyError,ValueError,RecursionError):
        return handler.send(b'{}',code=400)
    with _lock:
        if credentials(root) is not None:
            return handler.send_error(409)
        salt = secrets.token_bytes(16)
        digest = derive(raw,salt)
        with tempfile.NamedTemporaryFile(dir=root) as f:
            f.write(f'v1:{salt.hex()}:{digest.hex()}'.encode())
            f.flush()
            os.fsync(f.fileno())
            try:
                os.link(f.name,root/'admin-hash')
            except FileExistsError:
                return handler.send_error(409)
    handler.send(b'{}')

def valid(header, expected):
    global _cached
    if isinstance(expected,bytes):
        return hmac.compare_digest(header,expected)
    if not header.startswith(b'Basic ') or len(header)>1024:
        return False
    try:
        raw = base64.b64decode(header[6:],validate=True)
    except ValueError:
        return False
    if not raw.startswith(b'admin:'):
        return False
    salt,digest = expected
    tag = hmac.digest(_cache_key,salt+digest+raw,'sha256')
    with _lock:
        if _cached and hmac.compare_digest(tag,_cached):
            return True
        if hmac.compare_digest(derive(raw[6:],salt),digest):
            _cached = tag
            return True
    return False

def check(handler, expected):
    if expected is None:
        return handler.send_error(403)
    if valid(handler.headers.get('Authorization','').encode('latin1'),expected):
        return True
    handler.send_response(401)
    handler.send_header('WWW-Authenticate','Basic realm="PantherSub", charset="UTF-8"')
    handler.send_header('Cache-Control','no-store')
    handler.send_header('Content-Length','0')
    handler.end_headers()
    return False
