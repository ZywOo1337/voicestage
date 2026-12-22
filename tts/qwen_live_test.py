"""使用网页的同一接口逐句合成，留存 16kHz 评测文件及单句耗时。"""
import io
import json
from pathlib import Path
import time
import urllib.request
import wave
import numpy as np
from scipy.signal import resample_poly


def main():
    root=Path('runs/qwen/test')
    folder=root/'best'
    folder.mkdir(parents=True,exist_ok=True)
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base='http://127.0.0.1:8768/api/'
    info=json.load(client.open(base+'info'))
    assert 'Qwen3-TTS' in info['speaker'],info['speaker']
    rows=[json.loads(line) for line in Path('runs/voice01/test.jsonl').read_text(encoding='utf8').splitlines()]
    seen={json.loads(line)['text'] for name in ('train','val') for line in Path('runs/qwen',name+'.jsonl').read_text(encoding='utf8').splitlines()}
    assert len(rows)==18 and all(r['split']=='test' and r['text'] not in seen for r in rows)
    for r in rows:
        f=folder/(r['key']+'.wav')
        if f.exists(): continue
        start=time.perf_counter()
        with client.open(base+'audition',data=json.dumps(dict(text=r['text'],style=r['style'])).encode(),timeout=120) as resp:
            buf=resp.read()
        seconds=round(time.perf_counter()-start,3)
        with wave.open(io.BytesIO(buf)) as w:
            assert w.getframerate()==24000 and w.getnchannels()==1
            x=np.frombuffer(w.readframes(w.getnframes()),'<i2').astype('float32')/32768
        y=resample_poly(x,2,3)
        with wave.open(str(f),'wb') as w:
            w.setparams((1,2,16000,0,'NONE',''))
            w.writeframes((np.clip(y,-1,1)*32767).astype('<i2').tobytes())
        print(r['key'],seconds,round(len(x)/24000,2),flush=True)
        with (root/'time.jsonl').open('a') as log:
            print(json.dumps(dict(key=r['key'],seconds=seconds,duration=len(x)/24000)),file=log)


if __name__=='__main__':
    main()
