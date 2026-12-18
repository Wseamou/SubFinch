"""Fetch only versioned public artifacts. Optional local cache must match the same hashes."""
import hashlib, platform, shutil, tarfile, tempfile, time, urllib.request, zipfile
from pathlib import Path

arch={'aarch64':'aarch64','x86_64':'x86_64'}[platform.machine()]
root=Path('/opt/tools')
root.mkdir(parents=True,exist_ok=True)
def get(url,sha,path):
    cached=Path('/assets')/url.rsplit('/',1)[1]
    for i in range(3):
        try:
            with (cached.open('rb') if cached.is_file() else urllib.request.urlopen(url,timeout=120)) as f, path.open('wb') as out:
                shutil.copyfileobj(f,out)
            with path.open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=sha:raise ValueError('SHA256 mismatch: '+path.name)
            return
        except OSError:
            if i==2:raise
            time.sleep(3*(i+1))
def unpack(src,name,mode):
    dest=root/name
    with src, dest.open('wb') as out:
        shutil.copyfileobj(src,out)
    dest.chmod(mode)
with tempfile.TemporaryDirectory() as work:
    file=Path(work)/'archive'
    get(f'https://github.com/denoland/deno/releases/download/v2.9.9/deno-{arch}-unknown-linux-gnu.zip',
        {'x86_64':'96d071a7efe3104f3aab665ea4cfd7be8268a9b0e1ecdb4648b0108da91dd909',
         'aarch64':'038787cef2029b4c8260abfea17bbfd7b7af2d62e023d4d629d0006848c36df1'}[arch],file)
    with zipfile.ZipFile(file) as z:unpack(z.open('deno'),'deno',0o755)
    name=f'biliupR-v1.3.8-{arch}-linux'
    get(f'https://github.com/biliup/biliup/releases/download/v1.3.8/{name}.tar.xz',
        {'x86_64':'1dd2d1c6128923e11210328f3cc0d07d2360cc02d506358b06b8a8605f6a33e5',
         'aarch64':'b7750b66eaf801899a3b89a693efe62f09f492a72fafe265ff0fe3f4b6fe681d'}[arch],file)
    with tarfile.open(file,'r:xz') as z:
        for key in ['biliup','THIRD-PARTY-NOTICES.txt']:
            unpack(z.extractfile(name+'/'+key),key,0o755 if key=='biliup' else 0o644)
model=Path('/opt/whisper-small')
model.mkdir(exist_ok=True)
for name,sha in {
    'config.json':'b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828',
    'model.bin':'3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671',
    'tokenizer.json':'fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab',
    'vocabulary.txt':'34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913'
}.items():
    get('https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/'+name,sha,model/name)
