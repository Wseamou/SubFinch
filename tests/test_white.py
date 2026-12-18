import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch
import pipeline as p
import white_subtitles as white


class WhiteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)

    def test_geometry(self):
        for w,h,x,y,size in [(2160,3840,1080,3264,168),(1080,1920,540,1632,84),
                             (1080,1080,540,972,62),(3840,2160,1920,2000,113)]:
            with self.subTest(size=(w,h)):
                white.write_vlog_ass(self.d, [(30000,31500,'你好，FURIA')], w,h)
                ass = (self.d/'white.ass').read_text()
                self.assertIn(f'PlayResX: {w}\nPlayResY: {h}',ass)
                self.assertIn(f'Style: White,{white.FACE},{size},&H00FFFFFF',ass)
                self.assertIn(fr'\pos({x},{y})',ass)
                self.assertIn(r'\blur',ass)
                self.assertEqual(ass.count('Dialogue:'),2)
                self.assertIn(',0,1,0,0,2,',ass)

    def test_missing_or_changed_font_stops_before_encoding(self):
        bad = self.d/'missing.otf'
        (self.d/'zh.json').write_text('[[100,800,"字幕"]]')
        (self.d/'final.mp4').write_bytes(b'original')
        (self.d/'zh.srt').write_text('original')
        with patch.object(white,'FONT',bad), patch.object(p,'probe_video',return_value=((360,640),'Duration: 00:00:01.00')),patch.object(p,'run') as encoder:
            with self.assertRaisesRegex(RuntimeError,'缺少指定字幕字体'):
                p.render(self.d)
            bad.write_bytes(b'invalid')
            with self.assertRaisesRegex(RuntimeError,'校验失败'):
                p.render(self.d)
            encoder.assert_not_called()
            self.assertEqual((self.d/'final.mp4').read_bytes(),b'original')
            self.assertEqual((self.d/'zh.srt').read_text(),'original')

    def test_unsupported_glyph_after_first_batch(self):
        chars=''.join(chr(i) for i in range(0x4e00,0x4e40))+chr(0x10fffd)
        with self.assertRaisesRegex(RuntimeError, '缺字|未能唯一匹配'):
            with white.checked_filter(self.d,p.FF,[(0,1000,chars)]):
                self.fail('bad glyph was not rejected')
        self.assertFalse(list(self.d.glob('psfont-*')))

    def test_system_fallback_rejected(self):
        for log in ['', 'fontselect: (X, 500, 0) -> /system/font.ttf, 0, Bad',
                    'fontselect: (X, 500, 0) -> NotoSansCJKsc-Medium, 0, NotoSansCJKsc-Medium\nfontselect: (Y, 400, 0) -> Arial, 0, Arial']:
            with self.assertRaises(RuntimeError):
                white.check_log(log)

    def test_square_render(self):
        p.run(self.d,p.FF,'-v','error','-f','lavfi','-i','color=s=720x720:d=1','source.mp4')
        (self.d/'zh.json').write_text(json.dumps([[0,800,'FURIA，冲啊！']]))
        p.render(self.d)
        self.assertIn(r'\pos(360,648)',(self.d/'white.ass').read_text())
        self.assertEqual(p.probe_video(self.d,'final.mp4')[0], (720,720))
