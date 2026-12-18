import os,pty,select,shutil,subprocess,tempfile,threading,time,json
from pathlib import Path
home=Path(os.getenv('DATA','data')).resolve()/'bilibili'
cookie=Path(os.getenv('BILI_COOKIE') or home/'cookies.json').resolve()
def exe():
    return shutil.which(os.getenv('BILIUP') or str(Path(__file__).resolve().parent/'vendor/biliup')) or shutil.which('/vendor/biliup') or shutil.which('biliup')
def env():
    return {k:os.environ[k] for k in ('HOME','PATH','LANG','TMPDIR','TERM') if k in os.environ}
def check():
    binary=exe()
    if not binary:raise ValueError('未安装 biliup')
    p=subprocess.run([binary,'upload','--help'],text=True,capture_output=True,timeout=10,env=env())
    if p.returncode or not all(k in p.stdout for k in ('--copyright','--source','--title','--desc','--tag','--tid')):raise ValueError('投稿参数不兼容')
    return binary
lock=threading.Lock()
stop=threading.Event()
running=False
png=None
message=''
def state():
    with lock:return dict(installed=bool(exe()),saved=cookie.is_file(),running=running,qr=bool(png),message=message)
def start():
    global running,message
    with lock:
        if running:return
        if cookie.parent!=home:raise ValueError('外部凭据请在命令行更新')
        if not exe():raise ValueError('未安装 biliup')
        stop.clear()
        running=True
        message='正在生成二维码…'
        threading.Thread(target=login,daemon=True).start()
def login():
    global running,png,message
    result='登录未完成，请重新生成二维码'
    try:
        home.mkdir(mode=0o700,parents=True,exist_ok=True)
        home.chmod(0o700)
        with tempfile.TemporaryDirectory(dir=home) as td:
            qr=Path(td)/'qrcode.png'
            new=Path(td)/'cookies.json'
            master,slave=pty.openpty()
            proc=None
            try:
                proc=subprocess.Popen([exe(),'-u',str(new),'login'],cwd=td,stdin=slave,stdout=slave,stderr=slave,env=env(),start_new_session=True)
                deadline=time.monotonic()+150
                prompt=b''
                chosen=False
                while time.monotonic()<deadline and not stop.is_set() and proc.poll() is None:
                    if select.select([master],[],[],0.2)[0]:
                        buf=os.read(master,8192)
                        if not chosen:
                            prompt=(prompt+buf)[-6000:]
                            if '网页Cookie登录2'.encode() in prompt:
                                if '❯ 短信登录'.encode() not in prompt or '扫码登录'.encode() not in prompt:raise ValueError()
                                os.write(master,b'\x1b[B\r')
                                chosen=True
                    if chosen and not png and qr.is_file():
                        content=qr.read_bytes()
                        if content.startswith(b'\x89PNG') and content.endswith(b'IEND\xaeB\x60\x82'):
                            with lock:
                                png=content
                                message='请用哔哩哔哩 App 扫码，并在手机上确认'
                if stop.is_set():result='已取消'
                elif proc.poll()==0 and chosen and new.is_file():
                    if not json.loads(new.read_text()).get('cookie_info'):raise ValueError()
                    new.chmod(0o600)
                    new.replace(cookie)
                    result='扫码成功，凭据已保存到本机'
            finally:
                if proc and proc.poll() is None:
                    proc.kill()
                    proc.wait()
                os.close(master)
                os.close(slave)
    except Exception:result='扫码失败，请检查版本和网络后重试'
    finally:
        with lock:
            running=False
            png=None
            message=result

