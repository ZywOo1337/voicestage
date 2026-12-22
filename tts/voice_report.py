"""把通过验证的参数和权重另存为可用检查点，同时生成自包含试听页。"""
import argparse
import base64
import json
from pathlib import Path
import shutil
import numpy as np
from tts.prosody import read_wav
from vits_data import STYLES


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def media(file):
    x=read_wav(file)
    peaks=np.array([max(abs(g)) for g in np.array_split(x,120)])
    levels=np.clip(29*(peaks/max(.01,np.percentile(peaks,97)))**.7,1,29)
    return dict(length=round(len(x)/16000,4),peaks=np.rint(levels).astype(int).tolist(),
                src="data:audio/wav;base64,"+base64.b64encode(file.read_bytes()).decode("ascii"))


def build(args):
    root=args.validation
    names=args.profiles
    if len(names)==1:
        names*=len(STYLES)
    if len(names)!=3:
        raise ValueError('需提供一套配置，或每种语气各一套配置')
    chosen=dict(zip(STYLES,names))
    score=read(root/'summary.json')
    profile={s:read(root/p/'prosody.json')[s] for s,p in chosen.items()}
    meta=read(args.model/'adapter.json')
    assert meta==read(root/'weights.json')
    items={s:[] for s in STYLES}
    for row in read(root/'sentences.json'):
        style=row['style']
        f=row['key']+'.wav'
        assert row['split']=='val'
        clips=[media(p/f) for p in (args.data/'wav',root/'previous',root/chosen[style])]
        items[style].append(dict(text=row['text'],tracks=clips))
    assert all(len(v)==5 for v in items.values())
    old=score['previous']['全部']
    current=[score[p][s] for s,p in chosen.items()]
    result={k:sum(s[k]*s['n'] for s in current)/sum(s['n'] for s in current)
            for k in ('span','relative_error','pause_error')}
    result['cer']=sum(s['edits'] for s in current)/sum(s['chars'] for s in current)
    rows=''
    for stat,title,fmt in [('span','平均语音时长','{:.2f} 秒'),('relative_error','平均时长偏差','{:.1%}'),
                           ('pause_error','句内最长停顿平均偏差','{:.2f} 秒'),('cer','自动转写字错率','{:.1%}')]:
        rows+=f'<tr><td>{title}</td><td>{fmt.format(old[stat])}</td><td>{fmt.format(result[stat])}</td></tr>'
    page=Path(__file__).with_name('compare.html').read_text(encoding='utf8')
    payload=json.dumps(items,ensure_ascii=False).replace('<',r'\u003c')
    page=page.replace('__EPOCH__',str(meta['total_epochs'])).replace('__STATS__',rows).replace('__DATA__',payload)
    args.out.mkdir(parents=True,exist_ok=False)
    target=args.out/'best'
    shutil.copytree(args.model,target)
    (target/'prosody.json').write_text(json.dumps(profile,ensure_ascii=False,indent=2),encoding='utf8')
    report=dict(profiles=chosen,validation_count=15,previous=old,current=result,source=str(args.model))
    (args.out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    (args.out/'index.html').write_text(page,encoding='utf8')
    print(report)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--validation',type=Path,default=Path('runs/pace02'))
    p.add_argument('--model',type=Path,default=Path('runs/gpu02_tts/best'))
    p.add_argument('--data',type=Path,default=Path('runs/voice01'))
    p.add_argument('--out',type=Path,default=Path('runs/voice02'))
    p.add_argument('--profiles',nargs='+',required=True)
    build(p.parse_args())
