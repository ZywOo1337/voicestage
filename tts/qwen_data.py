"""用已核对的原始时间戳重切 24 kHz。只读训练、验证清单。"""
import hashlib
import json
from pathlib import Path
import wave
import av
import numpy as np

ROOT = Path('runs/qwen')
DATA = Path('data')


def lines(p):
    return [json.loads(line) for line in p.read_text(encoding='utf8').splitlines() if line]


def prepare():
    wav = ROOT/'wav'
    wav.mkdir(parents=True,exist_ok=True)
    ledger = {r['key']:r for r in lines(DATA/'clips.jsonl')}
    sources = {r['sha']:r['name'] for r in json.loads((DATA/'qa/scan.json').read_text(encoding='utf8'))}
    rows = []
    for split in ['train','val']:
        for row in lines(Path('runs/voice01')/(split+'.jsonl')):
            r = ledger[row['key']]
            assert row['split']==r['split']==split and r['kind']=='tts'
            rows.append(dict(row,source=r['source_sha256'],start=r['start_sec'],end=r['end_sec']))
    assert len(set(r['key'] for r in rows))==len(rows)
    assert not ({r['text'] for r in rows if r['split']=='val'} & {r['text'] for r in rows if r['split']=='train'})
    hashes=set()
    for sha in sorted(set(r['source'] for r in rows)):
        src = DATA/'手机录音'/sources[sha]
        with src.open('rb') as f:
            assert hashlib.file_digest(f,'sha256').hexdigest()==sha
        with av.open(str(src)) as container:
            resampler=av.AudioResampler(format='s16',layout='mono',rate=24000)
            blocks = [a.to_ndarray().ravel() for frame in container.decode(audio=0) for a in resampler.resample(frame)]
            blocks.extend(a.to_ndarray().ravel() for a in resampler.resample(None))
            raw=np.concatenate(blocks)
        for r in rows:
            if r['source']!=sha: continue
            x=raw[round(r['start']*24000):round(r['end']*24000)]
            path=wav/(r['key']+'.wav')
            digest=hashlib.sha256(x.tobytes()).hexdigest()
            assert digest not in hashes and 12000<len(x)<240000
            hashes.add(digest)
            with wave.open(str(path),'wb') as w:
                w.setparams((1,2,24000,0,'NONE',''))
                w.writeframes(x.tobytes())
            r.update(audio=path.as_posix(),pcm=digest,duration=len(x)/24000)
    ref=next(r['audio'] for r in rows if r['key']=='t0_0_01' and r['split']=='train')
    for split in ['train','val']:
        batch=[dict(r,ref_audio=ref) for r in rows if r['split']==split]
        print(split,len(batch),round(sum(r['duration'] for r in batch),2))
        (ROOT/(split+'.jsonl')).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in batch),encoding='utf8')


if __name__=='__main__':
    prepare()
