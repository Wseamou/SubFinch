import sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import app,glossary as g,video_rules as vr,media_filter as mf

class Generic(unittest.TestCase):
 def test_empty_custom_legacy(self):
    with tempfile.TemporaryDirectory() as td,patch.object(g,'FILE',Path(td)/'glossary.tsv'):
        self.assertEqual(g.load(),[])
        self.assertEqual(g.hints([], 'Mirage'),[])
        old=Path(td)/'cs2.tsv'
        old.write_text('科技\tneural network|NN\t神经网络')
        self.assertEqual(g.hints(g.load(),'NN')[0][-1],'神经网络')
        rev=g.save('旅行\t登場|搭乗券\t登机牌',g.version(g.load()))
        self.assertTrue(g.hints(g.load(),'搭乗券を見せて'))
        g.save('',rev)
        self.assertTrue(old.exists())
        self.assertEqual(g.load(),[])
 def test_preview(self):
    r=dict(vr.DEFAULT,enabled=True,include=['coffee','手冲'],exclude=['预告'],minimum=25,maximum=80)
    self.assertFalse(vr.reason(r,dict(title='ＣＯＦＦＥＥ',duration=25),'shorts'))
    self.assertTrue(vr.reason(r,dict(title='手冲预告',duration=45),'shorts'))
    self.assertTrue(vr.reason(r,dict(title='手冲'),'shorts'))
    self.assertTrue(vr.reason(r,dict(title='手冲',duration=81),'shorts'))
    self.assertTrue(vr.reason(dict(r,mode='all'),dict(title='手冲',duration=80),'videos'))
    self.assertFalse(vr.reason(dict(r,mode='all'),dict(title='手冲 coffee',duration=80),'videos'))
    self.assertTrue(vr.reason(dict(r,kind='videos'),dict(title='手冲',duration=70),'shorts'))
    self.assertFalse(vr.reason(dict(r,enabled=False),{},'videos'))
 def test_validate(self):
    for change in [dict(enabled=1),dict(mode='some'),dict(minimum=10,maximum=3),dict(include='X'),dict(exclude=[' ']),dict(kind='x')]:
        with self.assertRaises(ValueError):vr.validate(dict(vr.DEFAULT,**change))
 def test_scan_modes(self):
    for strict in (False,True):
        with tempfile.TemporaryDirectory() as td,patch.object(app,'DATA',Path(td)),patch.object(mf,'handle',return_value=strict):
            app.db('create table jobs(vid text primary key,title text,url text,state text,msg text,day text)')
            app.db('create table channels(url text primary key,active int,live int,note text,checked int default 0,watch_only int,since_ts int)')
            mf.init(app.db)
            with sqlite3.connect(Path(td)/'main.db') as c:
                vr.save(c,dict(vr.DEFAULT,enabled=True,exclude=['预告']),0)
            with sqlite3.connect(Path(td)/'main.db') as c:
                self.assertEqual(vr.load(c)[1],1)
                with self.assertRaises(ValueError):vr.save(c,vr.DEFAULT,0)
            app.action(dict(op='add',url='https://www.youtube.com/@example',rights=True,shorts=True))
            def scan(items):app.scan(app.db('select * from channels')[0],items)
            old=dict(id='OLD12345678',title='预告')
            scan([old])
            self.assertFalse(mf.recent(app.db))
            items=[dict(id='AAA12345678',title='预告'),dict(id='BBB12345678',title='教程'),old]
            scan(items);scan(items)
            records={r['vid']:r['state'] for r in mf.recent(app.db)}
            self.assertEqual(records['AAA12345678'],'跳过')
            self.assertEqual(len(records),2 if strict else 1)
            jobs={r['vid']:r['state'] for r in app.db('select * from jobs')}
            self.assertEqual(jobs['AAA12345678'],'历史')
            self.assertEqual(jobs['BBB12345678'],'历史' if strict else '排队中')
            if strict:self.assertEqual(records['BBB12345678'],'待筛选')

class Http(unittest.TestCase):
 def test_filter_api(self):
    from threading import Thread
    from http.client import HTTPConnection
    import json
    with tempfile.TemporaryDirectory() as td,patch.object(app,'DATA',Path(td)):
        (Path(td)/'admin-password').write_text('legacy-test-only-1234')
        mf.init(app.db)
        server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            def request(path,body=None,auth=True,csrf=True):
                h={'Host':'127.0.0.1:'+str(app.PORT)}
                if auth:h['Authorization']=app.access.credentials(Path(td)).decode()
                if csrf:h['X-Token']=app.TOKEN
                conn=HTTPConnection(*server.server_address,timeout=3)
                conn.request('POST' if body else 'GET',path,json.dumps(body) if body else None,h)
                r=conn.getresponse();s=r.read();conn.close();return r.status,s
            self.assertEqual(request('/filters',auth=False)[0],401)
            self.assertIn(app.TOKEN.encode(),request('/filters')[1])
            self.assertEqual(request('/api',dict(op='rules_get'),csrf=False)[0],403)
            rules=dict(vr.DEFAULT,enabled=True,include=['访谈'])
            req=dict(op='rules_save',rev=0,rules=rules)
            self.assertEqual(request('/api',dict(op='rules_preview',rules=rules,title='新品',kind='videos'))[0],200)
            self.assertEqual(json.loads(request('/api',dict(op='rules_get'))[1])['rev'],0)
            self.assertEqual(request('/api',req)[0],200)
            self.assertEqual(request('/api',req)[0],400)
            self.assertEqual(json.loads(request('/api',dict(op='rules_get'))[1])['rules'],rules)
        finally:
            server.shutdown();server.server_close();thread.join()

 def test_setup(self):
    import base64
    with tempfile.TemporaryDirectory() as td,patch.object(app,'DATA',Path(td)):
        root=Path(td)
        self.assertIsNone(app.access.credentials(root))
        self.assertFalse((root/'admin-password').exists())
        salt=b'x'*16
        pw='测试密码-123456789'
        digest=app.access.derive(pw.encode(),salt)
        (root/'admin-hash').write_text(f'v1:{salt.hex()}:{digest.hex()}')
        auth=app.access.credentials(root)
        for value,ok in [(pw,True),(pw,True),('wrong',False)]:
            self.assertEqual(app.access.valid(b'Basic '+base64.b64encode(('admin:'+value).encode()),auth),ok)
