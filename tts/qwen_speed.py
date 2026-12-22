"""本机试听接口耗时和音频检查。重复请求单列用于验证缓存。"""
import json
import io
import wave
import time
import urllib.request
import argparse
from pathlib import Path

PROMPTS = [
    ('自然','第三页。'),
    ('轻快','准备好了，我们开始吧！'),
    ('提醒','计时器还有一分钟，请留意时间。'),
    ('自然','电脑先播放原声，随后播放合成的版本。'),
    ('轻快','你把杯子挪开一点，刚好能拍到整张桌子。'),
    ('提醒','图书馆还有十分钟闭馆，请收好随身物品。'),
]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('name')
    parser.add_argument('--port',type=int,default=8768)
    args=parser.parse_args()
    root=Path('runs/qwen/speed')/args.name
    root.mkdir(exist_ok=False,parents=True)
    url=f'http://127.0.0.1:{args.port}/api/'
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(150):
        try:
            info=json.load(client.open(url+'info',timeout=2))
            if 'Qwen3-TTS' in info['speaker']:break
        except OSError:pass
        time.sleep(1)
    else:raise RuntimeError('声台未就绪')
    for i,(style,text) in enumerate(PROMPTS):
        body=json.dumps(dict(style=style,text=text)).encode()
        times=[]
        for _ in range(2):
            start=time.perf_counter()
            raw=client.open(url+'audition',data=body,timeout=60).read()
            times.append(round(time.perf_counter()-start,4))
            if len(times)==1:src=raw
            else:assert src==raw
        with wave.open(io.BytesIO(raw)) as w:
            assert w.getframerate()==24000
            duration=w.getnframes()/24000
        (root/f'{i}.wav').write_bytes(raw)
        record=dict(i=i,style=style,text=text,first=times[0],cached=times[1],duration=duration)
        print(record,flush=True)
        with (root/'time.jsonl').open('a',encoding='utf8') as f:
            print(json.dumps(record,ensure_ascii=False),file=f)

if __name__=='__main__':
    main()
