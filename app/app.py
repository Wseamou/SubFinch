import os, access, base64
os.umask(0o077)
import media_filter,video_rules
import glossary
import bili_login as bili
from pipeline import *
import pipeline,hashlib,subtitle_review,task_progress
import sqlite3,threading,secrets,datetime,html
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from contextlib import closing
ROOT=Path(__file__).resolve().parent
ICON='data:image/svg+xml;base64,'+base64.b64encode((ROOT/'subfinch.svg').read_bytes()).decode('ascii')

def template(name):
    return (ROOT/name).read_text().replace('SUBFINCH_ICON',ICON)

DATA=Path(os.getenv('DATA','data')).resolve()
DATA.mkdir(exist_ok=True)
TOKEN=secrets.token_hex(24)
access.credentials(DATA)  # fail closed on invalid stored credentials
PORT=int(os.getenv('PORT','8765'))
LIVE=os.getenv('AUTO_PUBLISH')=='YES' and os.getenv('BILI_TID','').isdigit() and int(os.environ['BILI_TID'])>0
def db(sql,*params):
    with closing(sqlite3.connect(DATA/'main.db',timeout=20)) as c:
        c.row_factory=sqlite3.Row
        with c: return [dict(r) for r in c.execute(sql,params)]
db("create table if not exists channels (url text primary key, active int, live int, note text, checked int default 0)")
db("create table if not exists jobs (vid text primary key,title text,url text,state text,msg text default '',day text default '')")
db("create table if not exists uhd_retry (vid text primary key, attempt integer, due integer)")
def ensure_watch_mode():
    with closing(sqlite3.connect(DATA/'main.db',timeout=20)) as c, c:
        c.execute('begin immediate')
        fields={row[1] for row in c.execute('pragma table_info(channels)')}
        if 'watch_only' not in fields:
            c.execute('alter table channels add column watch_only integer not null default 0')
        if 'since_ts' not in fields:
            c.execute('alter table channels add column since_ts integer not null default 0')
        # Keep the queue closed even for workers running the previous version.
        c.execute("""create trigger if not exists watch_only_insert after insert on jobs
            when new.state='排队中' and exists (
                select 1 from channels where url=new.url and watch_only=1)
            begin
                update jobs set state='发现更新',msg='仅监控 · 未下载' where vid=new.vid;
            end""")
ensure_watch_mode()
media_filter.init(db)

UHD_DELAYS=(1800,5400,14400,64800)
def defer_4k(vid,reason):
    prior=db('select attempt from uhd_retry where vid=?',vid)
    idx=prior[0]['attempt'] if prior else 0
    if idx>=len(UHD_DELAYS):
        status(vid,'未达4K',str(reason))
        return
    due=int(time.time())+UHD_DELAYS[idx]
    db('insert or replace into uhd_retry values(?,?,?)',vid,idx+1,due)
    status(vid,'等待4K',f'未找到 4K，{UHD_DELAYS[idx]//60} 分钟后复查')
def wake_4k():
    db("update jobs set state='排队中',msg='' where state='等待4K' and vid in (select vid from uhd_retry where due<=?)",time.time())

def scan_strict(ch,items):
    with closing(sqlite3.connect(DATA/'main.db',timeout=20)) as con, con:
        con.row_factory=sqlite3.Row
        con.execute('begin immediate')
        current=con.execute('select * from channels where url=? and active=1',(ch['url'],)).fetchone()
        if current:
            media_filter.record(con,current,items,int(time.time()))

def screen_one():
    with closing(sqlite3.connect(DATA/'main.db',timeout=20)) as con, con:
        con.row_factory=sqlite3.Row
        con.execute('begin immediate')
        row=con.execute("""select s.*,c.since_ts from screenings s join channels c on c.url=s.url
            where c.active=1 and not c.watch_only and s.state='待筛选' and s.due<=?
            order by s.rowid limit 1""",(time.time(),)).fetchone()
        if not row:return False
        con.execute("update screenings set state='筛选中',updated=?,reason='' where vid=?",(int(time.time()),row['vid']))
    model=pipeline.MODEL
    attempt=row['tries']+1
    try:
        result=media_filter.screen(pipeline,db,row)
        if model!=pipeline.MODEL: raise ValueError('模型变更，重新筛选')
        if result['state']=='通过' and (result['score']<90 or not result.get('fingerprint')):
            raise ValueError('通过证据缺失')
    except Exception as e:
        # Never persist proxy URLs, API keys or raw external error bodies.
        stage='素材读取' if isinstance(e,(RuntimeError,subprocess.TimeoutExpired)) else '信息或模型核验'
        if attempt<3:
            delay=(300,1800)[attempt-1]
            result=dict(state='待筛选',reason=f'{stage}异常 · {delay//60} 分钟后重试',due=int(time.time())+delay)
        else:
            result=dict(state='筛选失败',reason=f'{stage}连续失败 · 已拦截，可手动重试')
    with closing(sqlite3.connect(DATA/'main.db',timeout=20)) as con, con:
        con.execute('begin immediate')
        allowed=con.execute('select 1 from channels where active and not watch_only and url=?',(row['url'],)).fetchone()
        if not allowed:
            con.execute("update screenings set state='待筛选',reason='频道已暂停',updated=? where vid=?",(int(time.time()),row['vid']))
            return True
        changed=con.execute("""update screenings set state=?,reason=?,score=?,updated=?,model=?,tries=?,due=?,
            fingerprint=?,duration=? where vid=? and state='筛选中'""",
            (result['state'],result['reason'],result.get('score'),int(time.time()),model,attempt,result.get('due',0),
             result.get('fingerprint'),result.get('duration'),row['vid'])).rowcount
        if changed and result['state']=='通过':
            con.execute("""update jobs set state='排队中',msg='严格筛选通过'
                where vid=? and url=? and state='历史'""",(row['vid'],row['url']))
    return True

def screener():
    while True:
        try:
            if not screen_one():time.sleep(5)
        except sqlite3.Error:
            # Only this single worker claims screenings. Release an uncommitted result.
            time.sleep(10)
            try: db("update screenings set state='待筛选',reason='数据库忙，重新核验' where state='筛选中'")
            except sqlite3.Error: pass

def scan(ch,items):
    url=ch['url']
    if media_filter.handle(url):return scan_strict(ch,items)
    if ch['checked']:
        # Only a prefix above the first known video is new. Older tail entries
        # can resurface when an upload is removed or a listing is reordered.
        known={r['vid'] for r in db('select vid from jobs where url=?',url)}
        split=next((n for n,x in enumerate(items) if x.get('id') in known),len(items))
    else:
        split=0
    with closing(sqlite3.connect(DATA/'main.db',timeout=20)) as con, con:
        con.execute('begin immediate')
        rules,_=video_rules.load(con)
        for n in range(len(items)-1,-1,-1):
            item=items[n]
            v=item['id']
            if re.fullmatch('[A-Za-z0-9_-]{11}',v):
                fresh=n<split and (not item.get('timestamp') or item['timestamp']>=ch.get('since_ts',0))
                if fresh and video_rules.skip(con,rules,item,url):continue
                state=('发现更新' if ch.get('watch_only') else '排队中') if fresh else '历史'
                con.execute("insert or ignore into jobs(vid,title,url,state,msg) values(?,?,?,?,?)",(v,item.get('title') or v,url,state,'仅监控 · 未下载' if state=='发现更新' else ''))
        con.execute('update channels set checked=?,note=? where url=?',(int(time.time()),'已检查 · '+time.strftime('%H:%M'),url))
def monitor():
    while True:
        for ch in db('select * from channels where active=1 and checked<?',time.time()-300):
            try:
                data=run(DATA,'yt-dlp','--ignore-config','--flat-playlist','--playlist-end','15','-J',ch['url'],timeout=100)
                listing=json.loads(data)
                media_filter.check_listing(ch['url'],listing)
                items=listing['entries']
                if not items: raise ValueError('频道为空')
                scan(ch,items)
            except Exception as e: db('update channels set note=? where url=?',str(e)[-180:],ch['url'])
        time.sleep(15)
def status(v,s,msg=''):
    task_progress.state(v,s)
    db('update jobs set state=?,msg=? where vid=?',s,msg,v)
def process(j):
    v=j['vid']
    if not media_filter.approved(db,v,j.get('url')):
        raise ValueError('严格模式未通过，禁止制作')
    d=DATA/v;d.mkdir(exist_ok=True)
    if v in ('demo-h','demo-v'):
        vertical=v.endswith('v')
        size='360x640' if vertical else '640x360'
        run(d,FF,'-v','error','-y','-f','lavfi','-i','color=c=0x14363c:s='+size+':d=4','-f','lavfi','-i','sine=frequency=320:duration=4','-af','volume=0.12','-c:v','libx264','-c:a','aac','source.mp4')
        (d/'zh.json').write_text('[[100,1900,"欢迎观看本期视频！"],[2000,3900,"出发吧！"]]')
    elif not (d/'source.mp4').exists():
        status(v,'下载中')
        if not (d/'ffmpeg').exists(): (d/'ffmpeg').symlink_to(FF)
        try: download(d,v,j.get('url',''))
        except ResolutionError as exc:
            if is_short(j.get("url")): raise
            defer_4k(v,exc)
            return
    if j.get('url'):
        check_source(d,j['url'])
        db('delete from uhd_retry where vid=?',v)
    if not (d/'zh.json').exists():
        status(v,'转录翻译中')
        translate(d,j['title'])
        db('update jobs set title=? where vid=?',(d/'title.txt').read_text(),v)
    real=v not in ('demo-h','demo-v')
    if real:
        status(v,'二次校对中','分析原声与停顿')
        subtitle_review.review(d,lambda info: status(v,'二次校对中',info))
    status(v,'压制中')
    render(d)
    if real:subtitle_review.seal(d)
    w,h=probe_video(d,'final.mp4')[0]
    if source_info(j.get('url')):
        title=posting_title((d/'title.txt').read_text(),j['url'],(w,h))
        db('update jobs set title=? where vid=?',title,v)
    label='Shorts · ' if is_short(j.get('url')) else ''
    status(v,'已制作',f'{label}{w}×{h}'+(' · 二次校对通过' if real else ''))
def post_one():
    if not LIVE or not bili.cookie.is_file() or not bili.exe():return
    day=str(datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date())
    if len(db('select vid from jobs where day=?',day))>=5:return
    ready=db("select jobs.* from jobs join channels using(url) where active and live and not watch_only and state='已制作' order by jobs.rowid limit 1")
    if not ready:return
    v=ready[0]['vid']
    if not media_filter.approved(db,v,ready[0]['url']):
        status(v,'失败','严格模式未通过，禁止投稿')
        return
    if not subtitle_review.approved(DATA/v):
        status(v,'失败','缺少二次校对记录或成片已变化，请重新处理')
        return
    db("update jobs set state='投稿中',day=? where vid=?",day,v)
    url=ready[0]['url']
    try: status(v,'已提交',publish(DATA/v,v,url))
    except ResolutionError as e:
        db("update jobs set state=?,msg=?,day='' where vid=?",quality_error(url),str(e),v)
    except Exception: status(v,'需核对','请核对创作中心，避免重复投稿')
def quality_error(url):
    return '尺寸异常' if is_short(url) else '未达4K'

def worker():
    while True:
        wake_4k()
        post_one()
        q=db("select j.* from jobs j left join channels c using(url) where state='排队中' and (j.url='' or (c.active and not c.watch_only)) order by j.rowid limit 1")
        if q:
            j=q[0]
            try: process(j)
            except ResolutionError as e: status(j['vid'],quality_error(j['url']),str(e))
            except Exception as e: status(j['vid'],'失败',str(e)[-300:])
        else: time.sleep(1)
def inbox():
    return {x.name:x for x in (ROOT/'inbox').glob('*') if x.suffix.lower()=='.mp4' and not x.is_symlink() and x.is_file()}
import_lock=threading.Lock()
def enqueue_local(name,preview):
    if not pipeline.KEY or not pipeline.MODEL: raise ValueError('请先配置 Gemini')
    src=inbox().get(name)
    if not src: raise ValueError('文件不存在或不可用')
    with import_lock:
        with src.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
        v=('preview-' if preview else 'local-')+digest[:20]
        if db('select vid from jobs where vid=?',v): raise ValueError('此文件已添加过，请查看任务列表')
        d=DATA/v
        d.mkdir(exist_ok=True)
        temp=d/'importing.mp4'
        if preview:
            run(d,FF,'-nostdin','-v','error','-y','-i',str(src),'-t','60','-c','copy',str(temp))
        else:
            shutil.copy2(src,temp)
            with temp.open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=digest: raise ValueError('文件仍在变化，请稍后重试')
        temp.replace(d/'source.mp4')
        (d/'sha256.txt').write_text(digest)
        db("insert into jobs(vid,title,url,state) values(?,?,'','排队中')",v,('首分钟 · ' if preview else '全片 · ')+src.stem)
def action(a):
    op=a['op'];u=a.get('url','').strip()
    if op=='configure':
        if db("select vid from jobs where state in ('转录翻译中','二次校对中')"):raise ValueError('请等待当前翻译完成')
        pipeline.configure(a['key'].strip(),a['model'].strip())
    elif op=='screen_retry':
        db("update screenings set state='待筛选',tries=0,due=0,reason='手动重试',updated=? where vid=? and state='筛选失败'",int(time.time()),a['vid'])
    elif op=='local':enqueue_local(a['name'],a.get('preview') is not False)
    elif op=='demo':
        for k,name in [('h','横屏 Vlog'),('v','竖屏 Shorts')]:
            db("insert or ignore into jobs(vid,title,url,state) values(?,?,'','排队中')",'demo-'+k,'本地字幕测试 · '+name)
    elif op=='add':
        m=re.fullmatch(r'(?:https://)?(?:www\.)?youtube\.com/(@[\w.-]+|channel/UC[\w-]{22})(?:/(?:videos|shorts))?/?',u)
        if not m: raise ValueError('请填写频道主页')
        watch=a.get('rights') is not True
        if watch and a.get('live'): raise ValueError('仅监控模式不可投稿')
        for kind in ('videos','shorts'):
            if a.get(kind):
                db('insert or ignore into channels(url,active,live,note,watch_only,since_ts) values(?,1,?,?,?,?)','https://www.youtube.com/'+m[1]+'/'+kind,int(bool(a.get('live'))),'等待首次检查',int(watch),int(time.time()))
    elif op=='toggle': db('update channels set active=1-active where url=?',u)
    elif op=='retry': db("update jobs set state='排队中',msg='' where vid=? and state='失败'",a['vid'])
    else: raise ValueError('未知请求')
class Handler(BaseHTTPRequestHandler):
    def send(self,b,mime='application/json',code=200):
        self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.send_header('X-Frame-Options','DENY');self.end_headers();self.wfile.write(b)
    def log_message(self,*args):pass
    def allowed(self):return self.headers.get('Host') in ['localhost:'+str(PORT),'127.0.0.1:'+str(PORT)]
    def do_GET(self):
        if not self.allowed():return self.send_error(403)
        if self.path=='/healthz':return self.send(b'{"ok":true}')
        auth=access.credentials(DATA)
        if auth is None and self.command=='GET' and self.path in ('/','/setup','/filters','/glossary'):
            page=template('setup.html').replace('SETUP_TOKEN',access.SETUP_TOKEN)
            return self.send(page.encode(),'text/html;charset=utf-8')
        if not access.check(self,auth):return
        if self.path=='/filters':
            return self.send(template('filters.html').replace('CSRF_TOKEN',TOKEN).encode(),'text/html;charset=utf-8')
        if self.path=='/glossary':return self.send(template('glossary.html').replace('CSRF_TOKEN',TOKEN).encode(),'text/html;charset=utf-8')
        if self.path=='/api/glossary':
            if self.headers.get('X-Token')!=TOKEN:return self.send_error(403)
            return glossary.serve(self)
        if self.path=='/':return self.send(template('index.html').replace('CSRF_TOKEN',TOKEN).encode(),'text/html;charset=utf-8')
        if self.path in ('/bili/status','/bili/qr'):
            if self.headers.get('X-Token')!=TOKEN:return self.send_error(403)
            if self.path=='/bili/status':return self.send(json.dumps(bili.state()).encode())
            with bili.lock:data=bili.png
            if not data:return self.send(b'','image/png',404)
            return self.send(data,'image/png')
        usage=re.fullmatch(r'/api/subtitles/([a-zA-Z0-9_-]{1,100})',self.path)
        if usage:
            if self.headers.get('X-Token')!=TOKEN:return self.send_error(403)
            return self.send(json.dumps(pipeline.smart.detail(DATA/usage[1])).encode())
        if self.path=='/api':
            return self.send(json.dumps(dict(model_switch=True,covers=True,glossary_enabled=True,quality_by_tab=True,watch_enabled=True,channels=[dict(c,strict=bool(media_filter.handle(c['url']))) for c in db('select * from channels')],screenings=media_filter.recent(db),jobs=task_progress.enrich(db("select * from jobs where state!='历史' order by rowid desc limit 100")),ai=bool(pipeline.KEY and pipeline.MODEL),live=LIVE,model=pipeline.MODEL,files=list(inbox()),asr='whisper-selective-v1')).encode())
        cover=re.fullmatch(r'/files/([a-zA-Z0-9_-]+)/cover[.]jpg',self.path)
        if cover:
            d=DATA/cover[1]
            path=d/'studio.jpg' if (d/'studio.jpg').exists() else d/'cover.jpg'
            if not path.is_file():return self.send_error(404)
            return self.send(path.read_bytes(),'image/jpeg')
        m=re.fullmatch('/files/([a-zA-Z0-9_-]+)/(zh.srt|final.mp4)',self.path)
        if m and m[2] in ('zh.srt','final.mp4'):
            p=DATA/m[1]/m[2]
            if p.is_file():
                size=p.stat().st_size
                start,end=0,size-1
                part=self.headers.get('Range')
                if part:
                    frag=re.fullmatch(r'bytes=([0-9]{0,18})-([0-9]{0,18})',part)
                    if frag and frag[1]:
                        start=int(frag[1])
                        if frag[2]:end=min(int(frag[2]),end)
                    elif frag and frag[2]:start=max(0,size-int(frag[2]))
                    else:start=size
                    if start>end:
                        self.send_response(416)
                        self.send_header('Content-Range',f'bytes */{size}')
                        self.end_headers()
                        return
                self.send_response(206 if part else 200)
                if part:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                self.send_header('Accept-Ranges','bytes')
                self.send_header('Content-Type','video/mp4' if m[2]=='final.mp4' else 'application/octet-stream')
                self.send_header('Content-Length',str(end-start+1))
                self.end_headers()
                try:
                    with p.open('rb') as f:
                        f.seek(start)
                        left=end-start+1
                        while left:
                            buf=f.read(min(256*1024,left))
                            if not buf:break
                            self.wfile.write(buf)
                            left-=len(buf)
                except (BrokenPipeError,ConnectionResetError):pass
                return
        self.send_error(404)
    def do_POST(self):
        if not self.allowed():return self.send_error(403)
        if self.path=='/setup':return access.setup(self,DATA)
        auth=access.credentials(DATA)
        if not access.check(self,auth):return
        if not self.allowed() or self.path!='/api' or self.headers.get('X-Token')!=TOKEN:return self.send_error(403)
        try:
            n=int(self.headers.get('Content-Length',0))
            if not 0<n<2000000:raise ValueError('请求大小错误')
            params=json.loads(self.rfile.read(n))
            if params['op']=='rules_get':
                with closing(sqlite3.connect(DATA/'main.db')) as con:
                    rules,rev=video_rules.load(con)
                return self.send(json.dumps(dict(rules=rules,rev=rev)).encode())
            if params['op']=='rules_save':
                with closing(sqlite3.connect(DATA/'main.db',timeout=20)) as con, con:
                    rev=video_rules.save(con,params['rules'],params['rev'])
                return self.send(json.dumps(dict(rev=rev)).encode())
            if params['op']=='rules_preview':
                if params['kind'] not in ('videos','shorts'):raise ValueError('类型无效')
                reason=video_rules.reason(video_rules.validate(params['rules']),params,params['kind'])
                return self.send(json.dumps(dict(reason=reason)).encode())
            if params['op']=='models':
                ids=pipeline.list_models(params.get('key',''))
                return self.send(json.dumps(dict(models=ids)).encode())
            if params['op']=='glossary_save':
                rev=glossary.save(params['text'],params['rev'])
                return self.send(json.dumps(dict(rev=rev)).encode())
            if params['op']=='bili_start':
                if LIVE:raise ValueError('请先关闭自动投稿再登录')
                bili.start()
            elif params['op']=='bili_stop':bili.stop.set()
            elif params['op']=='bili_check':
                bili.check()
                return self.send(json.dumps(dict(ok=True,saved=bili.cookie.is_file(),live=LIVE)).encode())
            else:action(params)
            self.send(b'{}')
        except Exception as e:self.send(str(e).encode(),'text/plain;charset=utf-8',400)
if __name__=='__main__':
    srv=ThreadingHTTPServer((os.getenv('BIND','127.0.0.1'),PORT),Handler)
    db("update jobs set state='排队中' where state in ('下载中','转录翻译中','二次校对中','压制中')")
    db("update jobs set state='需核对' where state='投稿中'")
    db("update screenings set state='待筛选',reason='服务重启后重新核验' where state='筛选中'")
    for fn in (monitor,worker,screener):threading.Thread(target=fn,daemon=True).start()
    srv.serve_forever()
