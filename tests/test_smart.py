import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import pipeline as p, subtitle_review as q, smart

class SmartTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d=d=Path(self.temp.name)
        (d/'source.mp4').touch()
        self.rows=[[100,2000,'早上好'],[15000,17500,'比赛还没开始']]
        smart.save(d/'zh.json',self.rows)
        smart.save(d/'routing.json',dict(engine='Whisper small',risk={'1':['语义存疑']}))
        mock=patch.object(q,'inspect',return_value=(28000,23,[]))
        mock.start();self.addCleanup(mock.stop)

    def test_only_doubtful_and_resume(self):
        with patch.object(q,'correct',return_value=[[15000,17500,'还没开赛']]) as m:
            for _ in range(2):q.review(self.d,lambda x:None)
            self.assertEqual(m.call_count,1)
            self.assertEqual(m.call_args.args[3:5],(14000,28000))
            self.assertEqual(smart.detail(self.d)['windows'],2)
            self.assertEqual(smart.read(self.d/'zh.json',[])[0],self.rows[0])

    def test_review_api_down_keeps_draft(self):
        with patch.object(q,'correct',side_effect=TimeoutError):
            q.review(self.d,lambda x:None)
            self.assertEqual(smart.read(self.d/'zh.json',[]),self.rows)
            self.assertEqual(smart.detail(self.d)['kept'],1)
            self.assertFalse(q.approved(self.d))

    def test_empty_response_does_not_silence(self):
        with patch.object(p,'run'),patch.object(p,'ask',return_value=[]) as a:
            q.review(self.d,lambda x:None)
            self.assertEqual(a.call_count,3)
            self.assertEqual(smart.read(self.d/'zh.json',[]),self.rows)

    def test_uncertainty_and_context(self):
        smart.save(self.d/'original.json',[[0,2000,'tá miado']])
        smart.save(self.d/'asr-quality.json',dict(engine='Whisper small',risk={}))
        with patch.object(p.glossary,'load',return_value=p.glossary.parse(p.glossary.DEFAULT.read_text())),patch.object(p,'ask',return_value=dict(title='比赛',lines=['他残血了'],uncertain=[1])) as a:
            p.translate(self.d,'CS2')
            self.assertIn('残血',a.call_args.args[0])
            self.assertIn('语义存疑',smart.read(self.d/'routing.json',{})['risk']['0'])

    def test_offline_failure_to_gemini(self):
        def fake(d,*args,**opts):(d/'audio0000.mp3').write_bytes(bytes(2000))
        with patch.object(p,'run',side_effect=fake),patch.object(smart,'local',side_effect=RuntimeError),patch.object(p,'ask',side_effect=[[[0,1300,'bom dia']],dict(title='早上好',lines=['早上好'])]):
            p.translate(self.d,'Test')
            self.assertEqual(smart.read(self.d/'routing.json',{})['engine'],'Gemini 备用听写')

    def test_billing_excludes_screening(self):
        resp=dict(usageMetadata=dict(promptTokenCount=100,cachedContentTokenCount=10,
             candidatesTokenCount=20,thoughtsTokenCount=30,totalTokenCount=150))
        smart.charge('gemini-3.6-flash',resp)
        with smart.billing(self.d,'review'):smart.charge('gemini-3.6-flash',resp)
        stats=smart.detail(self.d)
        self.assertEqual(stats['calls'],1)
        self.assertEqual(stats['tokens'],150)
        self.assertGreater(stats['usd'],0)

    def test_boundaries_and_split(self):
        self.assertEqual(list(smart.windows(28000,[[12400,15700,'x']],[])),[(0,12400),(12400,28000)])
        split=smart.fallback(p,[[0,6,'比赛开始了'*11]],0,6000,10)
        self.assertEqual(''.join(r[-1] for r in split),'比赛开始了'*11)
        self.assertEqual(split[-1][1],6000)
        self.assertTrue(smart.reasons(0,10000,[],dict(missing=[[5000,8000]])))

    def test_merge_only_neighbors(self):
        spans=[(0,10000),(10000,20000),(20000,30000)]
        self.assertEqual(smart.merge(spans,[],dict(missing=[[0,19000]])),[(0,20000),(20000,30000)])

    def test_mixed_language_cannot_pass_untranslated(self):
        with patch.object(p,'run'),patch.object(p,'ask',side_effect=[[[1,3,'That was the last thing.']],[[1,3,'That was the last thing.','那是最后一件事。']]]) as a:
            q.review(self.d,lambda x:None)
            self.assertEqual(a.call_count,2)
            self.assertEqual(smart.read(self.d/'zh.json',[])[1][-1],'那是最后一件事。')
