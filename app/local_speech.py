"""Isolated, offline CPU worker. The parent supplies mono 16k PCM."""
import json, sys
import numpy as np
from faster_whisper import WhisperModel

model, pcm = sys.argv[1:]
audio = np.fromfile(pcm,dtype='<i2').astype(np.float32)/32768
m = WhisperModel(model,device='cpu',compute_type='int8',cpu_threads=5,local_files_only=True)
segments, info = m.transcribe(audio,beam_size=3,vad_filter=True,
    condition_on_previous_text=False,word_timestamps=True)
from faster_whisper.vad import get_speech_timestamps
speech=[[v['start']//16,v['end']//16] for v in get_speech_timestamps(audio)]
print(json.dumps(dict(speech=speech,lang=info.language,prob=info.language_probability,
                      duration=round(1000*info.duration))),flush=True)
for s in segments:
    text=s.text.strip()
    if not text or s.end<=s.start:
        continue
    words=[w.probability for w in s.words or [] if w.word.strip()]
    flags=[]
    if s.avg_logprob < -1.05 or s.no_speech_prob>.48 or s.compression_ratio>2.25:
        flags.append('听写存疑')
    if not words or sum(words)/len(words)<.68 or min(words)<.12:
        flags.append('低置信词')
    if info.language_probability<.58:
        flags.append('语种存疑')
    print(json.dumps([round(s.start*1000),round(s.end*1000),text,flags]),flush=True)
