import os,tempfile,unittest
from unittest.mock import patch
tmp=tempfile.TemporaryDirectory()
os.environ.update(DATA=tmp.name,AUTO_PUBLISH='NO')
import app,pipeline
class Tests(unittest.TestCase):
 def test_scoped_proxy(self):
    with patch.dict(os.environ,YOUTUBE_PROXY='http://proxy.invalid:8080'), patch('pipeline.subprocess.run') as call:
        call.return_value.returncode=0
        for cmd in ['yt-dlp','ffmpeg','biliup']:
            pipeline.run(tmp.name,cmd,'--version')
            self.assertEqual(call.call_args.args[0],(cmd,'--proxy','http://proxy.invalid:8080','--version') if cmd=='yt-dlp' else (cmd,'--version'))
 def test_channel(self):
    a=dict(op='add',url='https://www.youtube.com/@example',rights=True,videos=True)
    app.action(a);app.action(a)
    c=app.db('select * from channels')
    self.assertEqual(len(c),1)
    app.scan(c[0],[dict(id='01234567890')])
    for i in range(2):app.scan(app.db('select * from channels')[0],[dict(id='01234567891')])
    self.assertEqual([j['state'] for j in app.db('select * from jobs order by vid')],['历史','排队中'])
    with self.assertRaises(ValueError):app.action(dict(a,url='https://localhost'))
 def test_pipeline(self):
    for k in ['demo-v','demo-h']:
        app.process(dict(vid=k))
        self.assertTrue((app.DATA/k/'white.ass').is_file())
        d=app.DATA/k
        pipeline.run(d,pipeline.FF,'-v','error','-xerror','-i','final.mp4','-map','0:v','-map','0:a','-f','null','-')
        self.assertIn('出发吧',(d/'zh.srt').read_text())
 def test_translation(self):
    d=app.DATA/'fake';d.mkdir()
    (d/'original.json').write_text('[[100,2000,"Bora!"]]')
    with patch.object(pipeline,'ask',return_value={'title':'测试','lines':['冲啊！']}): pipeline.translate(d,'Test')
    self.assertIn('冲啊',(d/'zh.json').read_text())
    with patch.object(pipeline,'ask',return_value={'lines':[]}):
        with self.assertRaises(ValueError): pipeline.translate(d,'Test')
 def test_duplicate_guard(self):
    with patch.object(app,'publish') as p:
        app.post_one();p.assert_not_called()
 def test_custom_key(self):
    with patch.object(pipeline,'KEY',''),patch.object(pipeline,'MODEL',''),patch('urllib.request.urlopen') as url:
        url.return_value.__enter__.return_value.read.return_value=b'{"supportedGenerationMethods":["generateContent"]}'
        app.action(dict(op='configure',key='fake-test-key-123456',model='gemini-test'))
        self.assertEqual(pipeline.MODEL,'gemini-test')
        self.assertNotIn('fake-test',url.call_args.args[0].full_url)
        with self.assertRaises(ValueError): pipeline.configure('invalid','bad')
 def test_import(self):
    src=app.DATA/'test.mp4'
    pipeline.run(app.DATA,pipeline.FF,'-v','error','-f','lavfi','-i','color=blue:d=2',str(src))
    with patch.object(app,'inbox',return_value={src.name:src}),patch.object(pipeline,'KEY','test'),patch.object(pipeline,'MODEL','gemini-test'):
        app.enqueue_local(src.name,True)
        j=app.db("select * from jobs where vid like 'preview-%'")[0]
        self.assertEqual(j['url'],'')
        self.assertTrue((app.DATA/j['vid']/'source.mp4').is_file())
        with self.assertRaises(ValueError):app.enqueue_local(src.name,True)
        with self.assertRaises(ValueError):app.enqueue_local('../bad',True)
 def test_uhd_guard(self):
    for size in [(3840,2160),(2160,3840),(4096,2160)]:
        with patch.object(pipeline,'probe_video',return_value=(size,' ')):
            pipeline.check_delivery(app.DATA)
    for pair in [((1920,1080),(3840,2160)),((3840,2160),(1920,1080)),((3840,2160),(2160,3840))]:
        with patch.object(pipeline,'probe_video',side_effect=[(s,'') for s in pair]),patch.object(pipeline,'run') as cli:
            with self.assertRaises(pipeline.ResolutionError):pipeline.publish(app.DATA,'fake')
            cli.assert_not_called()
 def test_uhd_retries(self):
    v='waiting-test'
    app.db("insert into jobs(vid,state) values(?,'排队中')",v)
    for i in range(4):
        with patch.object(app.time,'time',return_value=100):
            app.defer_4k(v,'no 4k')
            app.wake_4k()
        state=lambda: app.db('select state from jobs where vid=?',v)[0]['state']
        self.assertEqual(state(),'等待4K')
        app.wake_4k()
        self.assertEqual(state(),'排队中')
    app.defer_4k(v,'no 4k')
    self.assertEqual(state(),'未达4K')
 def test_uhd_reject_before_translation(self):
    v='low-source'
    d=app.DATA/v
    d.mkdir()
    pipeline.run(d,pipeline.FF,'-v','error','-f','lavfi','-i','color=blue:s=1920x1080:d=0.2','source.mp4')
    with patch.object(app,'translate') as translate:
        with self.assertRaises(app.ResolutionError):app.process(dict(vid=v,url='channel'))
        translate.assert_not_called()
 def test_caption_player_id(self):
    for text,width in [('这是 Vlog！Vlog！YEKINDAR 的 Vlog，懂吗？',23),('下一位登场的是 YEKINDAR，欢迎他！',10)]:
        output=pipeline.wrap_caption(text,width)
        self.assertIn('YEKINDAR',output)
        self.assertLessEqual(output.count('\n'),1)
        for line in output.splitlines():
            self.assertEqual(line,line.strip())
            self.assertLessEqual(sum(1 if c.isascii() else 2 for c in line),width*2)
 def test_caption_punctuation(self):
    self.assertEqual(pipeline.wrap_caption('今天早上才五度。现在回暖了。',10),'今天早上才五度。\n现在回暖了。')
 def test_white_ass(self):
    with patch.dict(os.environ,{'VLOG_INTRO_MS':'27000'}):
        pipeline.write_vlog_ass(app.DATA,[(410,2300,'FURIA\nYEKINDAR'),(30500,34000,'北京')])
    ass=(app.DATA/'white.ass').read_text()
    self.assertIn('&H00FFFFFF',ass)
    self.assertIn(r'{\b500\pos(1920,1910)}FURIA\NYEKINDAR',ass)
    self.assertIn(r'{\b500\pos(1920,2000)}北京',ass)
    self.assertEqual(ass.count('Dialogue: 0,'),2)
    self.assertEqual(ass.count('Dialogue: 1,'),2)
 def test_watch_only(self):
    u='https://www.youtube.com/@watchtest'
    app.action(dict(op='add',url=u,shorts=True))
    def channel():return app.db('select * from channels where url=?',u+'/shorts')[0]
    def items(*nums):return [dict(id='w%010d'%n) for n in nums]
    ch=channel()
    self.assertEqual((ch['watch_only'],ch['live']),(1,0))
    app.scan(ch,items(3,2))
    app.scan(channel(),items(4,3,1))
    app.scan(channel(),items(4,3,1))
    app.db("insert into jobs(vid,url,state) values(?,?,'排队中')",'w0000000005',ch['url'])
    self.assertEqual([r['state'] for r in app.db("select state from jobs where url=? order by vid",ch['url'])],['历史']*3+['发现更新']*2)
    with self.assertRaises(ValueError):app.action(dict(op='add',url=u,live=True,shorts=True))
 def test_quality_by_tab(self):
    shorts='https://www.youtube.com/@sampleteam/shorts'
    normal=shorts.replace('/shorts','/videos')
    self.assertTrue(pipeline.is_short(shorts))
    self.assertTrue(pipeline.is_short('https://www.youtube.com/channel/UC0000000000000000000000/shorts'))
    for url in (normal,'','https://www.youtube.com/@shorts/videos'):
        self.assertFalse(pipeline.is_short(url))
        self.assertEqual(pipeline.format_args(url),['-f',pipeline.UHD_FORMAT])
    for size in [(1080,1920),(1080,1440),(1080,1080),(1920,1080),(2160,3840)]:
        with patch.object(pipeline,'probe_video',return_value=(size,'')):
            pipeline.check_delivery(app.DATA,shorts)
            if size not in pipeline.UHD_SIZES:
                with self.assertRaises(pipeline.ResolutionError): pipeline.check_delivery(app.DATA,normal)
    with patch.object(pipeline,'probe_video',side_effect=[((1080,1920),''),((720,1280),'')]),patch.object(pipeline,'run') as cli:
        with self.assertRaises(pipeline.ResolutionError):pipeline.publish(app.DATA,'fake',shorts)
        cli.assert_not_called()
 def test_short_no_uhd_wait(self):
    u='https://www.youtube.com/@example/shorts'
    with patch.object(app,'download',side_effect=pipeline.ResolutionError('test')),patch.object(app,'defer_4k') as defer:
        with self.assertRaises(pipeline.ResolutionError):app.process(dict(vid='error-short',url=u))
        defer.assert_not_called()
    with patch.object(pipeline,'run',side_effect=RuntimeError('Requested format is not available')):
        with self.assertRaises(RuntimeError):pipeline.download(app.DATA,'fake',u)
        with self.assertRaises(pipeline.ResolutionError):pipeline.download(app.DATA,'fake',u.replace('/shorts','/videos'))
 @patch('subtitle_review.approved',return_value=True)
 def test_short_publish_routing(self,approved):
    u='https://www.youtube.com/@test_live/shorts'
    app.db("insert into channels(url,active,live) values(?,1,1)",u)
    app.db("insert into jobs(vid,url,state) values('live-short',?,'已制作')",u)
    with patch.object(app.bili,'cookie',app.DATA/'main.db'),patch.object(app.bili,'exe',return_value='mock'),patch.object(app,'LIVE',True),patch.object(app,'publish',return_value='BVfake') as submit:
        app.post_one()
        submit.assert_called_once_with(app.DATA/'live-short','live-short',u)
 @patch('subtitle_review.approved',return_value=True)
 def test_bili_args_offline(self,approved):
    d=app.DATA/'offline-submit';d.mkdir()
    (d/'title.txt').write_text('样片')
    with patch.object(pipeline,'check_delivery'),patch.object(app.bili,'check',return_value='fake'),patch.object(app.bili,'cookie',app.DATA/'main.db'),patch.dict(os.environ,BILI_TID='171'),patch('subprocess.run') as mock:
        mock.return_value.returncode=0
        mock.return_value.stdout=b'BV1234567890'
        mock.return_value.stderr=b''
        self.assertEqual(pipeline.publish(d,'12345678901'),'BV1234567890')
        args=mock.call_args.args[0]
        self.assertEqual(args[args.index('--copyright')+1],'2')
        self.assertEqual(args[args.index('--source')+1],'https://www.youtube.com/watch?v=12345678901')
        mock.return_value.stdout=b''
        with self.assertRaises(ValueError):pipeline.publish(d,'12345678901')
 @patch.object(pipeline,'AUTO_CHANNELS',{'sampleplayer':'KSCERATO'})
 def test_title_policy(self):
    u='https://www.youtube.com/@sampleplayer/videos'
    body='我们进决赛了！对阵 THE ONE Vlog - 2026 新加坡 Major'
    for prefix in ('KSCERATO | ','【KSCERATO中文字幕】','[4K] ','【4K】KSCERATO｜',''):
        self.assertEqual(pipeline.posting_title(prefix+body,u,(3840,2160)),'[4K]'+body)
    shorts=u.replace('/videos','/shorts')
    self.assertEqual(pipeline.posting_title('[4K] 训练日',shorts,(1080,1920)),'训练日')
    self.assertEqual(pipeline.posting_title('训练日',shorts,(2160,3840)),'[4K]训练日')
    self.assertEqual(pipeline.posting_title('KSCERATO 的日常',u,(3840,2160)),'[4K]KSCERATO 的日常')
 @patch.object(pipeline,'AUTO_CHANNELS',{'sampleteam':'FURIA','sampleplayer':'KSCERATO'})
 def test_furia_template(self):
    d=app.DATA/'furia-plan';d.mkdir()
    (d/'title.txt').write_text('训练日')
    with patch.object(pipeline,'check_delivery'),patch.object(app.bili,'check',return_value='fake'),patch.object(app.bili,'cookie',app.DATA/'main.db'),patch.dict(os.environ,BILI_TID='171'),patch.object(pipeline,'probe_video',return_value=((3840,2160),'')):
        for tab in ('videos','shorts'):
            url='https://www.youtube.com/@sampleteam/'+tab
            self.assertIn('--write-thumbnail',pipeline.thumbnail_args(url))
            with self.assertRaises(ValueError):pipeline.submission_args(d,'12345678901',url)
            for name in ('yt-original.jpg','cover.jpg'):(d/name).touch()
            a=pipeline.submission_args(d,'12345678901',url)
            for k,v in {'title':'[4K]训练日','tid':'171','copyright':'2','tag':'中文字幕,FURIA','cover':str(d/'cover.jpg')}.items():
                self.assertEqual(a[a.index('--'+k)+1],v)
            self.assertIn(a[a.index('--source')+1],a[a.index('--desc')+1])
            (d/'yt-original.jpg').unlink()
        self.assertFalse(pipeline.thumbnail_args('https://www.youtube.com/@other/videos'))
        (d/'yt-original.jpg').touch()
        for handle,expected in pipeline.AUTO_CHANNELS.items():
            for tab in ('shorts','videos'):
                url='https://www.youtube.com/@'+handle+'/'+tab
                self.assertIn('--write-thumbnail',pipeline.thumbnail_args(url))
                a=pipeline.submission_args(d,'12345678901',url)
                self.assertEqual(a[a.index('--title')+1],'[4K]训练日')
                self.assertIn('@'+handle+' ',a[a.index('--desc')+1])
                self.assertIn(expected,a[a.index('--tag')+1])
                self.assertIn('--cover',a)
                self.assertEqual(a[a.index('--copyright')+1],'2')
 def test_lexicon_match(self):
    import glossary as g
    r=g.parse(g.DEFAULT.read_text())
    self.assertGreaterEqual(len(r),200)
    hits=g.hints(r,'Yekin dar ganhou o clutch! Faze vs paiN. Tamo junto, mano. Voce ta maluco?')
    values=[v for _,_,v in hits]
    for x in ('YEKINDAR','FaZe','paiN','兄弟','也太夸张了吧'):self.assertIn(x,values)
    self.assertNotIn('arT',[v for _,_,v in g.hints(r,'party started')])
 def test_lexicon_save(self):
    import glossary as g
    with patch.object(g,'FILE',app.DATA/'test-lex.tsv'):
        rev=g.version(g.load())
        g.save('战队\tFaZe\tFaZe',rev)
        self.assertEqual(g.load(),[['战队','FaZe','FaZe']])
        with self.assertRaises(ValueError):g.save('战队\tTeam\tTeam',rev)
        with self.assertRaises(ValueError):g.parse('a\tFaZe\ta\nb\tfaze\tb')
 def test_lexicon_prompt(self):
    d=app.DATA/'lexclip';d.mkdir()
    (d/'original.json').write_text('[[0,1500,"Mano, YEKINDAR ganhou o clutch contra a FaZe!"]]')
    with patch.object(pipeline.glossary,'load',return_value=pipeline.glossary.parse(pipeline.glossary.DEFAULT.read_text())),patch.object(pipeline,'ask',return_value=dict(title='测试',lines=['兄弟，YEKINDAR 拿下了对阵 FaZe 的残局！'])) as model:
        pipeline.translate(d,'CS2')
        text=model.call_args.args[0]
        for word in ['兄弟','残局','YEKINDAR','FaZe']: self.assertIn(word,text)
        self.assertNotIn('核子危机',text)
        self.assertTrue((d/'glossary-matches.json').is_file())
 def test_switch_models(self):
    with patch.object(pipeline,'KEY','test-only-never-sent'),patch.object(pipeline,'MODEL','gemini-a'),patch('urllib.request.urlopen') as query:
        read=query.return_value.__enter__.return_value.read
        read.return_value=b'{"models":[{"name":"models/gemini-b","supportedGenerationMethods":["generateContent"]},{"name":"models/gemini-b-image","supportedGenerationMethods":["generateContent"]},{"name":"models/gemini-z"}]}'
        self.assertEqual(pipeline.list_models(),['gemini-b'])
        read.return_value=b'{"supportedGenerationMethods":[]}'
        with self.assertRaises(ValueError): pipeline.configure('','gemini-b')
        self.assertEqual(pipeline.MODEL,'gemini-a')
        read.return_value=b'{"supportedGenerationMethods":["generateContent"]}'
        pipeline.configure('','gemini-b')
        self.assertEqual(pipeline.MODEL,'gemini-b')
        self.assertEqual(pipeline.KEY,'test-only-never-sent')

class SubFinchBrand(unittest.TestCase):
 def test_pages(self):
    import base64,xml.etree.ElementTree as ET
    self.assertTrue(ET.fromstring(base64.b64decode(app.ICON.split(',')[1])).tag.endswith('svg'))
    for page in ('setup','index','glossary','filters'):
        html=app.template(page+'.html')
        self.assertIn('SubFinch',html)
        self.assertIn(app.ICON,html)
        self.assertNotIn('SUBFINCH_ICON',html)
        self.assertNotIn('panthersub',html.lower())
