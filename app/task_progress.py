"""Latest measurement only. One worker writes, API readers take snapshots."""
from math import ceil, isfinite
from threading import Lock
from time import monotonic

_lock = Lock()
_active = {}
_states = {'下载中', '转录翻译中', '二次校对中', '压制中'}


def state(vid, name):
    with _lock:
        if name not in _states:
            _active.pop(vid, None)
        elif _active.get(vid, {}).get('state') != name:
            _active[vid] = {'state': name}


def record(vid, label, done, total, *, eta=None, stream=None):
    with _lock:
        item = _active.get(vid)
        if item is None or done < 0:
            return
        if total <= 0:
            item.pop('data', None)
            return
        now = monotonic()
        key = (label, stream)
        if item.get('key') != key or done < item['done']:
            item.update(key=key, start=now, changed=now)
        elif done > item['done']:
            item['changed'] = now
        if stream is None and done and now - item['start'] >= 1:
            eta = (now - item['start']) * (total - done) / done
        seconds = ceil(eta) if eta and eta > 0 and done < total else None
        item.update(done=done, data=dict(label=label, percent=min(100, int(100*done/total)),
                                         eta=seconds))


def enrich(jobs):
    with _lock:
        for job in jobs:
            item = _active.get(job['vid'])
            if not item or item['state'] != job['state'] or 'data' not in item:
                continue
            p = job['progress'] = item['data'].copy()
            age = monotonic() - item['changed']
            if p['eta']:
                # Don't count down past a stalled transfer or an overdue AI batch.
                if (job['state'] in ('下载中', '压制中') and age > 10) or age >= p['eta']:
                    p['eta'] = None
                else:
                    p['eta'] = ceil(p['eta'] - age)
    return jobs


TEMPLATE = ('download:PS|%(info.format_id)s|%(info.vcodec)s|%(progress.downloaded_bytes)s'
            '|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.eta)s')


def download_line(vid, line):
    fields = line.strip().split('|')
    if len(fields) != 7 or fields[0] != 'PS':
        return
    _, fmt, codec, done, size, estimate, eta = fields
    def number(s):
        try:
            n = float(s)
            return n if isfinite(n) and n > 0 else 0
        except ValueError:
            return 0
    total = number(size) or number(estimate)
    downloaded = number(done)
    if not number(size):
        downloaded = min(downloaded, total * .99)
    record(vid, '音频下载' if codec == 'none' else '视频下载', downloaded,
           total, eta=number(eta), stream=fmt)


def encode_line(vid, duration_ms, line):
    key, _, val = line.strip().partition('=')
    if key == 'out_time_us' and val.isdigit():
        # Reserve completion for the end of the mux, not the last audio packet.
        record(vid, '视频压制', min(int(val)/1000, duration_ms * .99), duration_ms)
    elif key == 'progress' and val == 'end':
        record(vid, '视频压制', duration_ms, duration_ms)
