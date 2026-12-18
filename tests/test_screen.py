import os, tempfile, unittest, time, json
from unittest.mock import patch, Mock
from pathlib import Path
tmp=tempfile.TemporaryDirectory()
os.environ.update(DATA=tmp.name,AUTO_PUBLISH='NO')
import app, media_filter as m, pipeline as p
MEDIA={'fixture':'UC'+'0'*22}
FEEDS={'https://www.youtube.com/@fixture/'+k:'fixture' for k in ('videos','shorts')}
U=next(iter(FEEDS))
V='abc12345678'
vote=dict(cs2=True,furia_primary=True,mixed=False,type='team',score=95,video_entity='FURIA',audio_entity='',reason='主角是 FURIA')
meta=dict(title='FURIA celebrate')
result=dict(state='通过',score=95,reason='双审',duration=25,fingerprint=json.dumps(list(range(10))))

class Strict(unittest.TestCase):
 def setUp(self):
    fixture=patch.multiple(m,MEDIA=MEDIA,FEEDS=FEEDS,ALIASES=FEEDS)
    fixture.start();self.addCleanup(fixture.stop)
    d=tempfile.TemporaryDirectory()
    self.addCleanup(d.cleanup)
    s=patch.object(app,'DATA',Path(d.name));s.start();self.addCleanup(s.stop)
    app.db('create table jobs(vid text primary key,title text,url text,state text,msg text,day text)')
    app.db('create table channels(url text primary key,active int,live int,note text,checked int default 0,watch_only int,since_ts int)')
    m.init(app.db)
    app.action(dict(op='add',url=U,rights=True,live=True,videos=True))
    self.ch=app.db('select * from channels')[0]
    app.scan(self.ch,[dict(id='OLD12345678')])
    app.scan(self.ch,[dict(id=V),dict(id='OLD12345678')])
 def job(self):return app.db('select * from jobs where vid=?',V)[0]
 def test_baseline_and_debounce(self):
    app.scan(self.ch,[dict(id=V)])
    self.assertEqual([x['vid'] for x in m.recent(app.db)],[V])
    self.assertEqual([x['state'] for x in app.db('select state from jobs')],['历史']*2)
 def test_route(self):
    self.assertEqual(len(m.FEEDS),2)
    for u,h in m.FEEDS.items():
        self.assertEqual(p.source_info(u),(h,'FURIA'))
        m.check_listing(u,dict(channel_id=m.MEDIA[h]))
        self.assertEqual(p.posting_title('冠军',u,(3840,2160)),'[4K]冠军')
        with self.assertRaises(ValueError):m.check_listing(u,dict(channel_id='wrong'))
    self.assertFalse(m.handle('https://www.youtube.com/@example/videos'))
 def test_gate(self):
    info=dict(id=V,channel_id=m.MEDIA[m.handle(U)],timestamp=21,duration=10,title='FURIA')
    guard=lambda **kw:m.metadata_gate(dict(info,**kw),dict(url=U,since_ts=20),V,30)
    self.assertFalse(guard())
    self.assertTrue(guard(timestamp=20))
    for title in ['HLTV Confirmed','FURIA VALORANT','Full Match FURIA vs G2']:
        self.assertTrue(guard(title=title))
    with self.assertRaises(ValueError):guard(timestamp=None)
    self.assertTrue(guard(channel_id='wrong'))
 def test_weak_or_mixed(self):
    for k in [dict(mixed=True),dict(score=89),dict(cs2=False),dict(furia_primary=False),dict(video_entity='')]:
        self.assertFalse(m.verdict(dict(vote,**k),meta)[0])
    self.assertFalse(m.verdict(vote,dict(title='#FURIA'))[0])
    with self.assertRaises(ValueError):m.verdict(dict(vote,score=True),meta)
 def test_second_opinion(self):
    self.assertEqual(m.decide(Mock(side_effect=[vote,dict(vote,mixed=True)]),meta,[])['state'],'跳过')
    self.assertEqual(m.decide(Mock(side_effect=[vote,vote]),meta,[])['state'],'通过')
 def test_once(self):
    with patch.object(m,'screen',return_value=result):
        self.assertTrue(app.screen_one());self.assertFalse(app.screen_one())
    self.assertEqual(self.job()['state'],'排队中')
    self.assertTrue(m.approved(app.db,V,U))
    self.assertEqual(m.duplicate(app.db,25,list(range(10))),V)
    self.assertFalse(m.duplicate(app.db,27,list(range(10))))
 def test_fail_closed(self):
    with patch.object(m,'screen',side_effect=ValueError('sensitive')):
        for i in range(3):
            app.db('update screenings set due=0');self.assertTrue(app.screen_one())
    x=m.recent(app.db)[0]
    self.assertEqual(x['state'],'筛选失败');self.assertNotIn('sensitive',x['reason'])
    app.action(dict(op='screen_retry',vid=V))
    self.assertEqual(m.recent(app.db)[0]['tries'],0)
    self.assertEqual(self.job()['state'],'历史')
 def test_pause(self):
    def pause(*a):app.action(dict(op='toggle',url=U));return result
    with patch.object(m,'screen',side_effect=pause):
        app.screen_one();self.assertFalse(app.screen_one())
    self.assertEqual(self.job()['state'],'历史')
 def test_no_bypass(self):
    with self.assertRaises(ValueError):app.process(self.job())
    app.db("update jobs set state='已制作' where vid=?",V)
    with patch.object(app,'LIVE',True),patch.object(app.bili,'cookie') as c,patch.object(app.bili,'exe',return_value='biliup'),patch.object(app,'publish') as pub:
        c.is_file.return_value=True
        app.post_one();pub.assert_not_called()
    self.assertEqual(self.job()['state'],'失败')
