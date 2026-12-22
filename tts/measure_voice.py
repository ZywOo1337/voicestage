"""在本机交叉转写并度量验证集节奏。不能作为独立测试、音色相似度或听众打分。"""
import argparse
import csv
import json
from pathlib import Path
import re
import numpy as np
from rapidfuzz.distance import Levenshtein
from pypinyin import lazy_pinyin
from tts.prosody import read_wav, timing
from vits_data import STYLES


def transcription():
    import sherpa_onnx as s
    folder=Path('models/qa-asr')
    rec=s.OfflineRecognizer.from_sense_voice(model=str(folder/'model.int8.onnx'),
        tokens=str(folder/'tokens.txt'),language='zh',use_itn=False,num_threads=3)
    def decode(x):
        stream=rec.create_stream()
        stream.accept_waveform(16000,x)
        rec.decode_stream(stream)
        return stream.result.text.strip()
    return decode


def evaluate(args):
    dest=args.out
    val=json.loads((dest/'sentences.json').read_text(encoding='utf8'))
    assert all(r['split']=='val' for r in val)
    names=['previous','weights_only','steady','clear','slow','lively']
    names += args.extra
    decode=transcription()
    outputs=[]
    by_mode={}
    if args.append:
        by_mode=json.loads((dest/'summary.json').read_text(encoding='utf8'))
        with (dest/'detail.csv').open(encoding='utf-8-sig') as f:
            outputs=[r for r in csv.DictReader(f) if r["mode"] not in args.extra]
    for name in (args.extra if args.append else ['recorded',*names]):
        block=[]
        for r in val:
            key=r['key']
            ref=read_wav(args.data/'wav'/(key+'.wav'))
            expected,pauses=timing(ref)
            x=read_wav(dest/name/(key+'.wav')) if name!='recorded' else ref
            if np.max(np.abs(x))<.01 or not np.isfinite(x).all():
                raise ValueError(f'{name}/{key}')
            span,gaps=timing(x)
            text=re.sub('[^一-龥]','',r['text'])
            hyp=re.sub('[^一-龥]','',decode(x))
            chars=len(text)
            edits=Levenshtein.distance(text,hyp)
            phone_edits=Levenshtein.distance(lazy_pinyin(text),lazy_pinyin(hyp))
            block.append(dict(mode=name,key=key,style=r['style'],text=text,asr=hyp,chars=chars,
                         edits=edits,phone_edits=phone_edits,span=round(span,3),target=round(expected,3),
                         relative_error=round(abs(span-expected)/expected,5),
                         longest_pause=round(max(gaps,default=0),3),ref_pause=round(max(pauses,default=0),3),
                         pause_error=round(abs(max(gaps,default=0)-max(pauses,default=0)),3)))
        summary={}
        for style in ['全部',*STYLES]:
            group=[r for r in block if r['style']==style or style=='全部']
            def total(k):return sum(x[k] for x in group)
            def avg(k):return round(total(k)/len(group),4)
            scores=dict(n=len(group),chars=total('chars'),edits=total('edits'),
                       cer=round(total('edits')/total('chars'),4),
                       phone_edits=total('phone_edits'),span=avg('span'),target=avg('target'),
                       relative_error=avg('relative_error'),pause_error=avg('pause_error'))
            summary[style]=scores
        by_mode[name]=summary
        print(name,summary['全部'],flush=True)
        outputs+=block
    (dest/'summary.json').write_text(json.dumps(by_mode,ensure_ascii=False,indent=2),encoding='utf8')
    with (dest/'detail.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=list(outputs[0]))
        w.writeheader()
        w.writerows(outputs)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--data',type=Path,default=Path('runs/voice01'))
    p.add_argument('--out',type=Path,default=Path('runs/pace02'))
    p.add_argument('--extra',nargs='*',default=[])
    p.add_argument('--append',action='store_true')
    evaluate(p.parse_args())
