"""User vocabulary: local, versioned TSV. English and pt-BR are matched as words."""
from functools import lru_cache
import os, re, json, hashlib, tempfile, unicodedata, fcntl
from pathlib import Path

ROOT=Path(__file__).resolve().parent
DEFAULT=ROOT/'glossary.tsv'
FILE=Path(os.getenv('DATA','data')).resolve()/'glossary.tsv'
def key(s):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)).split())
def parse(text):
    rows=[]; seen=set()
    for n,line in enumerate(text.lstrip('\ufeff').splitlines(),1):
        if not line.strip():continue
        fields=[s.strip() for s in line.split('\t')]
        if len(fields)!=3 or not all(fields) or any(len(x)>160 for x in fields):
            raise ValueError(f'第 {n} 行需要分类、原词、译法三列，每列 1–160 字符')
        group,src,dst=fields
        for part in set(key(x) for x in src.split('|')):
            ident=(group if group.startswith('点位·') else '',part)
            if not part or ident in seen:raise ValueError(f'第 {n} 行存在空白或重复原词：{part}')
            seen.add(ident)
        rows.append(fields)
    if len(rows)>3000:raise ValueError('词库最多 3000 条')
    return rows
def load():
    path=FILE if FILE.exists() else FILE.with_name('cs2.tsv')
    return parse(path.read_text(encoding='utf-8')) if path.exists() else []
def version(rows):
    return hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()
def save(text,rev):
    rows=parse(text)
    FILE.parent.mkdir(exist_ok=True,parents=True)
    with FILE.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if version(load())!=rev:raise ValueError('词库已变化，请导出当前编辑内容后刷新页面')
        with tempfile.NamedTemporaryFile(mode='w',dir=FILE.parent,encoding='utf8',delete=False) as f:
            f.writelines('\t'.join(r)+'\n' for r in rows)
        os.replace(f.name,FILE)
    return version(rows)
@lru_cache(maxsize=3)
def _patterns(rows):
    aliases={}
    for i,(_,src,_) in enumerate(rows):
        for t in src.split('|'):
            aliases.setdefault(key(t),[]).append(i)
    # Longest first: e.g., upper tunnels rather than the generic tunnels.
    pattern=re.compile(r'(?<!\w)(?:'+'|'.join(re.escape(k) for k in sorted(aliases,key=len,reverse=True))+r')(?!\w)')
    return aliases,pattern

def hints(rows,text):
    if not rows:return []
    aliases,pattern=_patterns(tuple(map(tuple,rows)))
    if not any(g.startswith('点位·') or g in ('选手档案','选手') for g,_,_ in rows):
        normalized=key(text)
        ids={i for m in pattern.finditer(normalized) for i in aliases[m[0]]}
        # Scripts normally written without separating spaces.
        for term,indices in aliases.items():
            if re.search('[ぁ-ヿ一-鿿ก-๛]',term) and term in normalized:ids.update(indices)
        return [rows[i] for i in sorted(ids,key=lambda i:(-len(rows[i][1]),i))[:32]]
    # Chinese map titles may touch neighbouring Han characters.
    hay=text
    for group,src,_ in rows:
        if group=='地图':
            for alias in src.split('|'):
                if re.fullmatch(r'[一-鿿][一-鿿 II]*',alias):hay=hay.replace(alias,' '+alias+' ')
    hits=[(m[0],aliases[m[0]]) for m in pattern.finditer(key(hay))]
    maps=set()
    for word,ids in hits:
        for i in ids:
            group,src,_=rows[i]
            if group=='地图':
                maps.add(src.split('|')[0].replace('Dust II','Dust2'))
    # Localisation hints only. A bare first name never overrides a full name.
    # Do not invent a map from a single ambiguous place name.
    if 'Nuke' in maps and 'Inferno' in maps and not re.search(r'(?i)de_inferno|(?:na|mapa|on) inferno',text):
        maps.discard('Inferno')
    travel=bool(re.search(r'(?i)\b(train station|by train|catch the train|take the train|train ticket|missed the train)\b',text))
    if travel:maps.discard('Train')
    game=bool(maps or re.search(r'(?i)(?<!\w)(?:cs2|counter.strike|round|clutch|callout|bomb|retake|tá no|tá na|tem um|tem dois|dois no|dois na|último no|último na|last|CT|TR|rush|smoke|flash|mid|AWP|plantou|cuidado|entrou|saiu|avançou)(?!\w)',text))
    people=game or bool(re.search(r'(?i)\b(furia|hltv|esports|player|jogador|team|coach|major|counter-strike)\b',text))
    scores={}
    spell={}
    places=[]
    for word,ids in hits:
        selected=[]; common=[]; others=[]
        for i in ids:
            group,src,dst=rows[i]
            if group.startswith('点位·'):
                name=group[3:]
                if name in maps:selected.append(i)
                elif name=='通用':common.append(i)
                elif not maps:others.append(i)
                continue
            if group in ('选手','选手档案'):
                if word in {'im','art','pr','ins','try','exit','drop','max','fear','device','story','rain','snow','frozen','happy','history','fame','liquid','rush','taco','fallen','zero','ultimate','shock','lake','sonic','doc','lucky','junior','summer','leaf','buzz','grim','icy','nota','bodyy','mir','fer','honda','spirit','blitz','saw','sick','techno'}:
                    canonical=src.split('|')[0]
                    if not people and len(text.split())>1:
                        if canonical==word or not re.search(r'(?<!\w)'+re.escape(canonical)+r'(?!\w)',text):continue
                if 'Mirage' in maps and word=='boltz' and 'ricardo' not in key(text):continue
            if group=='地图' and word=='train' and travel:continue
            if group=='地图' and word=='inferno' and 'Inferno' not in maps:continue
            if len(word)>scores.get(i,0):
                spell[i]=word
                scores[i]=len(word)
        if not game and len(text.split())>2 and word in {'meio','no meio','porta','céu','mercado','carro','banheiro','banco','barco','árvore','arvore','piscina','agua','cozinha','banana','fora','la fora','radio','escada','escadas','rampa','varanda','ponte','janela','hotel','igreja','biblioteca','metal','em cima','embaixo','chao','areia','elevador','pilar','rato','livraria','jardim','tapete','duck','market','bank','outside','water','van','car','window','kitchen','yellow','garden','corner','ground level','train'}:continue
        for i in (selected or common or others):
            places.append((len(word),i,word))

    # Send only the matched spelling, not the entire roster of real names.
    compact=[]
    for i in sorted(scores,key=lambda j:-scores[j]):
        r=rows[i]
        if r[0] in ('选手','选手档案'):
            word=spell[i]
            compact.append([r[0],word,r[2]])
        else:compact.append(r)
    chosen=set();extra=[]
    for _,i,word in sorted(places,key=lambda p:-p[0]):
        if i in chosen:continue
        chosen.add(i)
        group,_,dst=rows[i]
        extra.append([group,word,dst])
    # Keep map candidates in the audio recheck's first 16 hints as well.
    return compact[:6]+extra[:(18 if maps else 10)]+compact[6:32]

def hotwords(rows,limit=96):
    return ', '.join([dst for group,_,dst in rows if group in ('选手','战队','识别纠错')][:limit])
def serve(handler):
    rows=load()
    handler.send(json.dumps(dict(rows=rows,rev=version(rows),preset=parse(DEFAULT.read_text(encoding='utf8'))),ensure_ascii=False).encode())

@lru_cache(maxsize=3)
def _names(rows):
    # Only full multi-part names, never a bare first name. Shared surnames are not IDs.
    pairs={}
    for group,src,dst in rows:
        if group not in ('选手','选手档案'):continue
        for name in src.split('|')[1:]:
            if len(name.split())>=2 and all(len(w)>1 for w in name.split()):
                pairs[key(name)]=dst
    return pairs

def identify(rows,line):
    if not rows:return line
    names=_names(tuple(map(tuple,rows)))
    if not names:return line
    # Fold one source word at a time; use original character offsets even for
    # decomposed accents. Punctuation ends a name instead of bridging sentences.
    words=list(re.finditer(r"[\w\u0300-\u036f]+(?:[-'’][\w\u0300-\u036f]+)*",line))
    pos=0;out=[];i=0
    while i<len(words):
        start=words[i].start()
        for end in range(min(i+8,len(words)),i+1,-1):
            stop=words[end-1].end()
            name=key(line[start:stop])
            if name in names:
                out.extend([line[pos:start],names[name]])
                pos=stop;i=end
                break
        else:i+=1
    return ''.join(out)+line[pos:]
