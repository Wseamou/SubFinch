"""Pre-download filters: literal matching only, stored per installation."""
import json
import math
import unicodedata

DEFAULT = dict(enabled=False, kind='all', include=[], exclude=[], mode='any',
               minimum=0, maximum=0)

def norm(value):
    return ' '.join(unicodedata.normalize('NFKC',value).casefold().split())

def validate(raw):
    if not isinstance(raw, dict) or set(raw)!=set(DEFAULT):
        raise ValueError('筛选设置不完整')
    rules = raw.copy()
    if (type(raw['enabled']) is not bool or raw['kind'] not in ('all','videos','shorts')
            or raw['mode'] not in ('any','all')):
        raise ValueError('无效的筛选模式')
    for field in ('include','exclude'):
        words=raw[field]
        if not isinstance(words,list) or len(words)>80 or any(
                not isinstance(w,str) or not w.strip() or len(w)>80 for w in words):
            raise ValueError('每组最多 80 个关键词，每个 1–80 字')
        rules[field]=list(dict.fromkeys(w.strip() for w in words))
    lo,hi=raw['minimum'],raw['maximum']
    if any(type(x) is not int or not 0<=x<=604800 for x in (lo,hi)) or (hi and lo>hi):
        raise ValueError('时长须为 0–604800 的整数秒，最长不能小于最短')
    return rules

def reason(rules, item, kind):
    if not rules['enabled']:
        return ''
    if rules['kind'] not in ('all',kind):
        return '视频类型不符'
    title=norm(str(item.get('title') or ''))
    if not title and (rules['include'] or rules['exclude']):
        return '缺少标题'
    for w in rules['exclude']:
        if norm(w) in title:
            return '命中排除词：'+w
    check=all if rules['mode']=='all' else any
    if rules['include'] and not check(norm(w) in title for w in rules['include']):
        return '未满足标题关键词'
    lo,hi=rules['minimum'],rules['maximum']
    if lo or hi:
        seconds=item.get('duration')
        if type(seconds) not in (float,int) or not 0<seconds<=1e10 or not math.isfinite(seconds):
            return '时长未知'
        if seconds<lo:
            return '短于最短时长'
        if hi and seconds>hi:
            return '超过最长时长'
    return ''

def load(con):
    row=con.execute('select body,rev from video_rules where id=1').fetchone()
    return (validate(json.loads(row[0])),row[1]) if row else (DEFAULT.copy(),0)

def save(con, raw, rev):
    rules=validate(raw)
    con.execute('begin immediate')
    if type(rev) is not int or load(con)[1]!=rev:
        raise ValueError('设置已在别处更新，请刷新后再保存')
    con.execute('insert or replace into video_rules values(1,?,?)',(json.dumps(rules),rev+1))
    return rev+1

def skip(con,rules,item,url):
    why=reason(rules,item,url.rstrip('/').rsplit('/',1)[-1])
    if not why:
        return False
    vid=item['id']
    title=str(item.get('title') or vid)[:300]
    inserted=con.execute("insert or ignore into jobs(vid,title,url,state,msg) values(?,?,?,'历史',?)",
                         (vid,title,url,why)).rowcount
    if inserted:
        con.execute("""insert into screenings(vid,url,title,state,reason,updated)
                    values(?,?,?,'跳过',?,strftime('%s','now'))""",(vid,url,title,'规则 · '+why))
    return True
