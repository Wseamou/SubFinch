import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
import subtitle_review as q
class ReviewTests(unittest.TestCase):
 def test_bad_ranges(self):
    for batch in ([[0,1,'好'],[.3,1,'行']],[[0,99,'a']],[[0,.1,'啊']],[[0,1,'长句'*14]],[[1,1.5,' ']],[[1,1.5,'好']]):
        with self.assertRaises(ValueError):q.normalize(batch,0,2000,10,[(800,1700)])
 def test_boundaries(self):
    self.assertEqual(list(q.windows(65000,[24200,50000])),[(0,24200),(24200,50000),(50000,65000)])
    self.assertEqual(q.normalize([[.3,1,'早安'],[.97,2,'再见']],2000,5000,10,[]),[[2300,3000,'早安'],[3000,4000,'再见']])
 def test_real_audio_pipeline_and_cache(self):
    with tempfile.TemporaryDirectory() as folder:
        d=Path(folder)
        q.p.run(d,q.p.FF,'-v','error','-f','lavfi','-i','color=s=320x180:d=3','-f','lavfi','-i','sine=duration=3','-c:v','libx264','source.mp4')
        orig=[[1000,2000,'测试']]
        q.write(d/'zh.json',orig)
        with patch.object(q.p,'ask',side_effect=[[[0,99,'越界']],[[.2,1.2,'校准']]]) as ask:
            q.review(d,lambda x:None)
            q.review(d,lambda x:None)
            self.assertEqual(ask.call_count,2)
        self.assertEqual(json.loads((d/'zh.first.json').read_text()),orig)
        self.assertEqual(json.loads((d/'zh.json').read_text()),[[200,1200,'校准']])
        self.assertFalse(q.approved(d))
        q.p.render(d);q.seal(d)
        self.assertTrue(q.approved(d))
        (d/'zh.srt').write_text('changed')
        self.assertFalse(q.approved(d))
 def test_resume_and_preserve(self):
    with tempfile.TemporaryDirectory() as folder:
        d=Path(folder)
        (d/'source.mp4').touch()
        q.write(d/'zh.json',[[0,1500,'测试']])
        with patch.object(q,'inspect',return_value=(45000,23,[])),patch.object(q,'correct',side_effect=[[[300,1600,'校对']],ValueError('bad')]):
            with self.assertRaises(ValueError):q.review(d,print)
        self.assertEqual(q.digest(d/'zh.first.json'),q.digest(d/'zh.json'))
        self.assertFalse(q.approved(d))
        with patch.object(q,'inspect',return_value=(45000,23,[])),patch.object(q,'correct',return_value=[[30000,31000,'修正']]) as c:
            self.assertEqual(q.review(d,print)['after'],2)
            self.assertEqual(c.call_count,1)
 def test_publish_blocked(self):
    with patch.object(q.p,'submission_args',return_value=['fake']),patch('subprocess.run') as cli:
        with self.assertRaises(ValueError):q.p.publish(Path('/nonexistent'),'fake')
        cli.assert_not_called()
