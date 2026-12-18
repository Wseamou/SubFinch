"""Read optional per-instance settings. Never embed production feeds or credentials."""
import json,re
from pathlib import Path
CONFIG=Path('/config')
def key_file():
    f=CONFIG/'gemini_key'
    return f.read_text(encoding='utf-8').strip() if f.is_file() else ''

def channels():
    f=CONFIG/'channels.json'
    if not f.is_file():return {},{}
    cfg=json.loads(f.read_text(encoding='utf-8'))
    strict=cfg.get('strict',{})
    labels=cfg.get('labels',{})
    if set(cfg)-{'strict','labels'}:raise ValueError('Unknown channel setting')
    for group in (strict,labels):
        if not isinstance(group,dict) or not all(re.fullmatch(r'[\w.-]{1,64}',k) for k in group):
            raise ValueError('Expected channel handles without @')
    if not all(isinstance(v,str) and re.fullmatch(r'UC[\w-]{22}',v,re.ASCII) for v in strict.values()):
        raise ValueError('Invalid strict channel ID')
    if not all(isinstance(v,str) and re.fullmatch(r'[\w .-]{1,30}',v) for v in labels.values()):
        raise ValueError('Invalid channel label')
    return strict,labels
STRICT,LABELS=channels()
