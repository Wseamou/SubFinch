import unittest,glossary as g
r=g.parse(g.DEFAULT.read_text())
def values(q):
    return [dst for _,_,dst in g.hints(r,q)]
class Lex(unittest.TestCase):
    def test_maps(self):
        for m,s,t in [('Mirage','tapete','B二楼'),('Inferno','tapete','A二楼'),('Dust 2','fundo','A大'),('Nuke','inferno','三楼下'),('Ancient','rosquinha','甜甜圈'),('Anubis','barco','船位'),('Train','banana','B二楼'),('Cache','empilhadeira','叉车'),('Overpass','canudo','短管'),('Vertigo','amarelo','黄布'),('Cobble','galinheiro','鸡房')]:
            a=[v for k,w,v in g.hints(r,m+' '+s) if k.startswith('点位·')]
            self.assertEqual(a,[t],(m,s))
    def test_realname(self):
        for n,k in [('Yuri Boian','yuurih'),('Yuri Santos','yuurih'),('Gabriel Toledo','FalleN'),('Mareks Galinskis','YEKINDAR'),('Kaike Cerato','KSCERATO'),('Danil Golubenko','molodoy'),('Danil Kryshkovets','donk'),('Sid Macedo','sidde'),('Nikola Kovac','NiKo'),('Nemanja Kovac','huNter-')]:
            self.assertEqual(values(n),[k])
        self.assertNotIn('donk',values('Danil'))
        self.assertNotIn('molodoy',values('Danil'))
    def test_no_conflict(self):
        self.assertIn('下水道',values('Mirage rato'))
        self.assertNotIn('A二楼',values('Mirage tapete'))
        self.assertNotIn('香蕉道',values('Train banana'))
        self.assertNotIn('列车停放站；旅行场景译火车',values('take the train'))
        self.assertFalse(values('fui ao mercado comprar uma banana'))
        self.assertFalse(values('I want to try this device'))
    def test_unique(self):
        a='点位·Mirage\ttapete\tB二楼\n'
        b='点位·Inferno\ttapete\tA二楼\n'
        with self.assertRaises(ValueError):g.parse(a+a)
        self.assertEqual(len(g.parse(a+b)),2)
        self.assertTrue(len(g.hotwords(r,10).split(', '))==10)
    def test_all(self):
        errors=[]
        for group,src,dst in r:
            if group in ('选手','选手档案'):
                for alias in src.split('|')[1:]:
                    if dst not in values(alias): errors.append((alias,dst))
            if group.startswith('点位·') and group!='点位·通用':
                for alias in src.split('|'):
                    if dst not in values(group[3:]+' '+alias):errors.append((group,alias,dst))
        self.assertFalse(errors,errors)
if __name__=='__main__':unittest.main()

class Context(unittest.TestCase):
    def test_recheck_title(self):
        import subtitle_review as q, tempfile,json
        from unittest.mock import patch
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            (d/'source.mp4').touch()
            (d/'title.txt').write_text('这局荒漠迷城赢得漂亮')
            (d/'original.json').write_text('[[0,2000,"dois no tapete"]]')
            (d/'zh.json').write_text('[[0,2000,"两人在二楼"]]')
            with patch.object(g,'load',return_value=r),patch.object(q,'inspect',return_value=(3000,23,[])),patch.object(q,'correct',return_value=[[0,2000,'两人在B二楼']]) as c:
                q.review(d,lambda x:None)
                self.assertIn('B二楼',c.call_args.args[-1])
                self.assertNotIn('A二楼',c.call_args.args[-1])

class Identity(unittest.TestCase):
    def test_ids(self):
        self.assertEqual(g.identify(r,'Danil Golubenko ou Danil Kryshkovets?'),'molodoy ou donk?')
        self.assertEqual(g.identify(r,'Kaike Silva Cerato e Mareks Galinskis.'),'KSCERATO e YEKINDAR.')
        self.assertEqual(g.identify(r,'Yuri Boian ou Yuri Santos?'),'yuurih ou yuurih?')
        for text in ['Danil','Gabriel ou Yuri?','a banana','Danil. Golubenko','Kovač']:
            self.assertEqual(g.identify(r,text),text)
