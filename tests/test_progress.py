import json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import pipeline as p, task_progress as tp


class TestProgress(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d = Path(self.temp.name)
        self.v = self.d.name
        self.addCleanup(tp.state, self.v, '失败')

    def start(self, state):
        self.current = state
        tp.state(self.v, state)

    def read(self):
        return tp.enrich([dict(vid=self.v,state=self.current)])[0].get('progress')

    def test_encode(self):
        self.start('压制中')
        with patch.object(tp,'monotonic',return_value=100) as t:
            tp.record(self.v,'视频压制',0,60000)
            self.assertIsNone(self.read()['eta'])
            t.return_value=110
            tp.encode_line(self.v,60000,'out_time_us=15000000')
            self.assertEqual(self.read(),dict(label='视频压制',percent=25,eta=30))
            t.return_value=112
            self.assertEqual(self.read()['eta'],28)
            t.return_value=124
            self.assertIsNone(self.read()['eta'])
            tp.encode_line(self.v,60000,'out_time_us=61000000')
            self.assertLess(self.read()['percent'],100)
            tp.encode_line(self.v,60000,'progress=end')
            self.assertEqual(self.read()['percent'],100)
            self.start('已制作')
            self.assertIsNone(self.read())

    def test_download(self):
        self.start('下载中')
        tp.download_line(self.v,'not a progress line')
        tp.download_line(self.v,'PS|99|avc|200|NA|NA|NA')
        self.assertIsNone(self.read())
        tp.download_line(self.v,'PS|99|avc|200|NA|1000|12.4')
        self.assertEqual(self.read(),dict(label='视频下载',percent=20,eta=13))
        tp.download_line(self.v,'PS|88|none|100|200|NA|NA')
        self.assertEqual(self.read(),dict(label='音频下载',percent=50,eta=None))
        self.start('压制中')
        self.assertIsNone(self.read())

    def test_batches(self):
        self.start('转录翻译中')
        (self.d/'original.json').write_text(json.dumps([[j,j+1,'hello'] for j in range(100)]))
        observed=[]
        def ask(prompt):
            observed.append(self.read()['percent'])
            return dict(lines=['你好']*50,title='标题')
        with patch.object(p,'ask',side_effect=ask):
            p.translate(self.d,'title')
        self.assertEqual(observed,[0,50])
        self.assertEqual(self.read()['percent'],100)
        self.start('二次校对中')
        tp.record(self.v,'二次校对',0,3)
        self.start('二次校对中')
        self.assertEqual(self.read()['percent'],0)

    def test_reader(self):
        lines=[]
        p.run(self.d,sys.executable,'-c','print("a");print("b")',on_line=lines.append)
        self.assertEqual(lines,['a\n','b\n'])
        with self.assertRaisesRegex(RuntimeError,'出错'):
            p.run(self.d,sys.executable,'-c','import sys;sys.exit("出错")',on_line=lines.append)
        with self.assertRaisesRegex(RuntimeError,'超时'):
            p.run(self.d,sys.executable,'-c','import time;time.sleep(5)',timeout=.1,on_line=lines.append)
