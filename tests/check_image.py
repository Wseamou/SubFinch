"""Offline smoke check. Uses a private temporary state directory, no live accounts."""
import os,sys,time,tempfile,base64,subprocess,urllib.request,urllib.error,json,secrets
from pathlib import Path
sys.path.insert(0,'/app')
import bili_login,glossary,public_config
assert os.getuid()!=0
assert not public_config.STRICT and not public_config.LABELS
assert not public_config.key_file()
assert len(glossary.parse(glossary.DEFAULT.read_text()))==961
assert not (Path('/data')/'main.db').exists()
assert not bili_login.cookie.exists()
for name in ('deno','yt-dlp','biliup'):
    subprocess.run([name,'--version'],check=True)
bili_login.check()
from faster_whisper import WhisperModel
m=WhisperModel('/opt/whisper-small',device='cpu',compute_type='int8',cpu_threads=2,local_files_only=True)
print('Whisper small: loaded',flush=True)
with tempfile.TemporaryDirectory() as td:
    port='18742'
    env={**os.environ,'DATA':td,'BIND':'127.0.0.1','PORT':port,'AUTO_PUBLISH':'NO'}
    proc=subprocess.Popen([sys.executable,'app.py'],env=env)
    def read(path,auth=''):
        req=urllib.request.Request('http://127.0.0.1:'+port+path,headers={'Authorization':auth})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=3) as f:return f.read()
    try:
        for _ in range(60):
            try:
                if json.loads(read('/healthz'))['ok']:break
            except OSError:time.sleep(.15)
        else:raise RuntimeError('startup failed')
        import re
        token=re.search(rb"'X-Setup':'([0-9a-f]+)'",read('/'))[1].decode()
        pw=secrets.token_urlsafe(24).encode()
        def setup(password,confirm,key=token):
            req=urllib.request.Request('http://127.0.0.1:'+port+'/setup',
                json.dumps(dict(password=password,confirm=confirm)).encode(),
                {'Content-Type':'application/json','X-Setup':key})
            try:
                with urllib.request.urlopen(req,timeout=5) as r:return r.status
            except urllib.error.HTTPError as e:return e.code
        assert setup('short','short')==400
        assert setup(pw.decode(),'different')==400
        assert setup(pw.decode(),pw.decode(),'invalid')==403
        try:read('/api')
        except urllib.error.HTTPError as e:assert e.code==403
        else:raise RuntimeError('API open before setup')
        assert setup(pw.decode(),pw.decode())==200
        assert setup(pw.decode(),pw.decode())==409
        assert not (Path(td)/'admin-password').exists()
        assert pw not in (Path(td)/'admin-hash').read_bytes()
        for path in ('/', '/api','/bili/status','/glossary','/files/test/final.mp4'):
            try:read(path)
            except urllib.error.HTTPError as e:assert e.code==401
            else:raise RuntimeError('missing authentication')
        assert len(pw)>=24
        auth='Basic '+base64.b64encode(b'admin:'+pw).decode()
        state=json.loads(read('/api',auth))
        assert not any(state[k] for k in ['jobs','channels','screenings','files','live','ai'])
        assert b'PantherSub' in read('/',auth)
        assert b'CSRF_TOKEN' not in read('/glossary',auth)
        print('HTTP 200/401, private credentials, no feeds, jobs, API key or upload: OK')
    finally:
        proc.terminate()
        proc.wait(timeout=10)
