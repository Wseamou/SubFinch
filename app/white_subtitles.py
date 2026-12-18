"""One pinned ASS renderer for all frame shapes. No system-font fallback."""
from contextlib import contextmanager
from pathlib import Path
import hashlib
import os
import re
import subprocess
import tempfile

FACE = 'NotoSansCJKsc-Medium'
FONT = Path(__file__).resolve().parent / 'fonts' / (FACE + '.otf')
SHA256 = 'ca094f6b0001fb048ca39ddd797a0cdb0179e1e55c6561e111c49c3e6a61d7b7'


def line_limit(w, h):
    return 10 if w < h else 14 if w == h else 23


def layout(w, h):
    # ASS alignment 2: center of the bottom edge, not the top of the text.
    if w < h:
        return round(min(w * .078, h * .05)), round(h * .85)
    if w == h:
        return round(w * .057), round(h * .90)
    return round(min(h * 113/2160, w * .036)), round(h * 2000/2160)


def timecode(ms):
    return f'{ms//3600000}:{ms//60000%60:02}:{ms//1000%60:02}.{ms//10%100:02}'


def write_vlog_ass(d, cues, w=3840, h=2160):
    size, bottom = layout(w, h)
    size = max(1, size)
    intro_ms = int(os.getenv('VLOG_INTRO_MS', '27000')) if w > h else 0
    x = w // 2
    pad = round(w * .04)
    blur = max(1, round(8 * size / 113))
    shadow = max(1, round(5 * size / 113))
    spacing = round(1.5 * size / 113, 2)
    lines = [f"""[Script Info]
Title: White | {w}x{h}
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: White,{FACE},{size},&H00FFFFFF,&H00FFFFFF,&HFF000000,&HFF000000,0,0,0,0,100,100,{spacing},0,1,0,0,2,{pad},{pad},{h-bottom},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"""]
    for start, end, text in cues:
        line = text.replace('\n', r'\N')
        y = round(h * 1910/2160) if start < intro_ms else bottom
        prefix = f'{timecode(start)},{timecode(end)},White,,0,0,0,,'
        lines.append(fr'Dialogue: 0,{prefix}{{\b500\pos({x},{y+shadow})\1c&H000000&\1a&H68&\blur{blur}}}{line}')
        lines.append(fr'Dialogue: 1,{prefix}{{\b500\pos({x},{y})}}{line}')
    (d/'white.ass').write_text('\n'.join(lines)+'\n', encoding='utf-8')


def check_log(log):
    # The embedded face is reported by PostScript name, system fonts by path.
    selections = [line.split('->', 1)[-1].strip() for line in log.splitlines()
                  if 'fontselect:' in line]
    missing = re.search(r'Glyph (0x[0-9A-Fa-f]+) not found', log, re.I)
    if missing:
        raise RuntimeError(f'字幕字体缺字 U+{missing[1][2:]}，已停止压制，禁止回退')
    if not selections or any(not s.startswith(FACE + ', 0, ' + FACE) for s in selections):
        raise RuntimeError(f'未能唯一匹配指定字幕字体 {FACE}，已停止压制，禁止回退')


@contextmanager
def checked_filter(d, ff, cues):
    """Check the exact bytes and exercise all distinct glyphs before encoding."""
    if not cues:
        raise ValueError('字幕为空，停止压制')
    try:
        blob = FONT.read_bytes()
    except OSError as exc:
        raise RuntimeError(f'缺少指定字幕字体或不可读：{FONT.name}，停止压制') from exc
    if hashlib.sha256(blob).hexdigest() != SHA256:
        raise RuntimeError(f'指定字幕字体校验失败：{FONT.name}，停止压制')
    # One immutable copy per render, isolated from unrelated files in fonts/.
    with tempfile.TemporaryDirectory(dir=d, prefix='psfont-') as temp:
        root = Path(temp)
        (root/'face').mkdir()
        (root/'face'/FONT.name).write_bytes(blob)
        del blob
        chars = ''.join(sorted(set(''.join(t for _, _, t in cues)) - {'\n', ' '}))
        if not chars:
            raise ValueError('字幕为空，停止压制')
        chunks = [chars[i:i+32] for i in range(0, len(chars), 32)]
        write_vlog_ass(root, [(i*100, (i+1)*100, t) for i,t in enumerate(chunks)], 640, 360)
        fontdir = f'fontsdir={root.name}/face'
        proc = subprocess.run([ff, '-nostdin', '-hide_banner', '-loglevel', 'info', '-nostats',
            '-f', 'lavfi', '-i', 'color=s=640x360:r=10', '-vf', f'ass={root.name}/white.ass:{fontdir}',
            '-frames:v', str(len(chunks)), '-f', 'null', '-'], cwd=d,
            capture_output=True, timeout=60, text=True, errors='replace')
        if proc.returncode:
            raise RuntimeError('字幕字体预检失败，停止压制：' + proc.stderr[-180:])
        check_log(proc.stderr)
        yield 'ass=white.ass:' + fontdir
