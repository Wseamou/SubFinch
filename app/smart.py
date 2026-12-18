"""Optional local ASR, risk routing and per-job metering. No publishing code."""
import datetime, json, os, re, tempfile
from contextvars import ContextVar
from contextlib import contextmanager
from pathlib import Path

ROOT=Path(__file__).resolve().parent
import sys
RT=Path('/opt')
meter=ContextVar('subtitle_usage',default=None)

def save(path,value):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False))
    tmp.replace(path)

def read(path,default):
    try:return json.loads(path.read_text())
    except (ValueError,OSError):return default

@contextmanager
def billing(d,phase):
    marker=meter.set((d,phase))
    try:yield
    finally:meter.reset(marker)

def charge(model,response):
    if not meter.get():return
    d,phase=meter.get()
    try:
        u=response.get('usageMetadata') or {}
        ins=int(u.get('promptTokenCount',0))
        cached=min(int(u.get('cachedContentTokenCount',0)),ins)
        outs=int(u.get('candidatesTokenCount',0))+int(u.get('thoughtsTokenCount',0))
        total=int(u.get('totalTokenCount',ins+outs))
        # Standard tier list price, USD; not an invoice or free-tier check.
        cost=None
        if model=='gemini-3.6-flash' and total:
            rate=.75 if datetime.date.today()<datetime.date(2027,1,1) else 1.50
            cost=rate*(ins-.9*cached+5*outs)/1e6
        row=dict(model=model,phase=phase,total=total,usd=cost,inputs=ins,outputs=outs)
        with (d/'gemini-usage.jsonl').open('a') as log:print(json.dumps(row),file=log)
    except (ValueError,TypeError,AttributeError,OSError):pass

def detail(d):
    data=read(d/'smart-report.json',{})
    try:
        rows=[json.loads(x) for x in (d/'gemini-usage.jsonl').read_text().splitlines() if x]
        data.update(tokens=sum(r['total'] for r in rows),calls=len(rows),
                    usd=sum(r['usd'] for r in rows) if rows and all(r['usd'] is not None for r in rows) else None,
                    partial=any(not r['total'] for r in rows))
    except (OSError,ValueError,KeyError,TypeError):pass
    return data

def local(p,d):
    p.task_progress.record(d.name,'本地听写',0,1)
    with tempfile.TemporaryDirectory(dir=d) as tmp:
        pcm=Path(tmp)/'speech.pcm'
        p.run(d,p.FF,'-v','error','-nostdin','-i','source.mp4','-map','0:a:0',
              '-vn','-ar','16000','-ac','1','-f','s16le',str(pcm))
        ms=pcm.stat().st_size//32
        if not 0<ms<=10800000:raise ValueError('本地音轨长度超限')
        events=[]
        def receive(line):
            try:
                row=json.loads(line)
                events.append(row)
                if isinstance(row,list):p.task_progress.record(d.name,'本地听写',row[1],ms)
            except (ValueError,TypeError,IndexError):return
        p.run(d,sys.executable,'-I','-B',str(ROOT/'local_speech.py'),
              str(RT/'whisper-small'),str(pcm),on_line=receive,
              timeout=max(180,min(14400,ms//200)))
    if len(events)<2:raise ValueError('本地未识别到对白')
    rows=[];risk={}
    for s,e,text,flags in events[1:]:
        s=max(s,rows[-1][1] if rows else 0)
        if e<=s:continue
        if any(text.casefold()==x[2].casefold() for x in rows[-3:]):flags.append('短时重复')
        if flags:risk[str(len(rows))]=flags
        rows.append([s,e,text])
    if not rows:raise ValueError('听写为空')
    gaps=[]
    for start,end in events[0]['speech']:
        pos=start
        for s,e,_ in rows:
            if s>=end:break
            if e<=pos:continue
            if s-pos>1900:gaps.append([pos,s])
            pos=max(pos,e)
        if end-pos>1900:gaps.append([pos,end])
    return rows,dict(missing=gaps,engine='Whisper small',lang=events[0]['lang'],risk=risk)

def windows(ms,draft,gaps):
    # Never split a normal caption between two independent decisions.
    lo=0
    while ms-lo>18000:
        mid=[(a+b)//2 for a,b in gaps if 9000<=(a+b)//2-lo<=16500]
        hi=next((m for m in reversed(mid) if not any(s<m<e for s,e,_ in draft)),lo+14000)
        for s,e,_ in draft:
            if s<hi<e:
                hi=s if s>lo+6000 else min(e,lo+24000)
                break
        yield lo,hi
        lo=hi
    yield lo,ms

def untranslated(text):
    return not re.search(r'[一-鿿]',text) and len(re.findall(r'[A-Za-zÀ-ÿ]+',text))>=3

def reasons(lo,hi,draft,info):
    flags=set()
    if any(a<hi and b>lo for a,b in info.get('missing',[])):flags.add('疑似漏听')
    for i,(s,e,t) in enumerate(draft):
        if e<=lo or s>=hi:continue
        flags.update(info.get('risk',{}).get(str(i),[]))
        if untranslated(t):flags.add('疑似未译')
        if re.search(r'unclear|inaudible|听不清|不确定|\?\?|疑似|无法辨认',t,re.I):
            flags.add('听辨不清')
        if not 300<=e-s<=9000 or s<lo or e>hi:flags.add('时长异常')
    return sorted(flags)

def fallback(p,near,lo,hi,width):
    # Preserve the draft on a failed audio pass. Split long lines for rendering.
    result=[]
    for start,end,text in near:
        s=max(lo+round(start*1000),result[-1][1] if result else lo)
        e=min(hi,lo+round(end*1000))
        t=re.sub(r'[{}<>\\\r\n]','',text).strip()
        if e<=s or not t:continue
        chunks=[]
        while t:
            n=min(len(t),width*2-1)
            if n<len(t):
                cut=max(t.rfind(ch,0,n) for ch in '，。！？、 ')
                if cut>=n//2:n=cut+1
            chunks.append(t[:n].strip())
            t=t[n:].strip()
        for j,chunk in enumerate(chunks):
            left=s+(e-s)*j//len(chunks);right=s+(e-s)*(j+1)//len(chunks)
            if right>left and chunk:
                p.wrap_caption(chunk,width)
                result.append([left,right,chunk])
    return result

def merge(spans,draft,info):
    # Nearby uncertain captions share one request, not a fresh prompt per line.
    out=[]
    previous=False
    for lo,hi in spans:
        uncertain=bool(reasons(lo,hi,draft,info))
        if uncertain and previous and hi-out[-1][0]<=30000:
            out[-1]=(out[-1][0],hi)
        else:out.append((lo,hi))
        previous=uncertain
    return out
