"""在固定验证句上比较合成节奏；不使用独立测试集。"""
from pathlib import Path
import argparse
import hashlib
import json
import re
import time
import numpy as np
from tts.prosody import phrases, read_wav, timing
from vits_data import STYLES


def rows(source,split):
    data=[json.loads(l) for l in (source/(split+'.jsonl')).read_text(encoding='utf8').splitlines() if l.strip()]
    assert all(r['split']==split and r['kind']=='tts' for r in data)
    return data


def rhythm(source):
    values={s:[] for s in STYLES}
    rates={s:[] for s in STYLES}
    for r in rows(source,'train'):
        span,pauses=timing(read_wav(source/'wav'/(r['key']+'.wav')))
        if len(phrases(r['text'],300))==2 and pauses:
            values[r['style']].append(max(pauses))
        rates[r['style']].append(len(re.findall('[一-龥]',r['text']))/(span-sum(pauses)))
    return {s:dict(pause_ms=int(round(np.clip(np.median(values[s]) if values[s] else .35,.22,.52)*1000)),
                   syllables_sec=round(float(np.median(rates[s])),2),count=len(values[s])) for s in STYLES}


def profiles(stats):
    for name,scale,noise,jitter in [
        ('steady',(.93,1,.93),.45,.16),
        ('clear',(.83,.92,.82),.46,.18),
        ('slow',(.74,.84,.75),.46,.18),
        ('lively',(.82,.91,.81),.59,.30)]:
        yield name,{s:dict(rate=scale[i],pause_ms=stats[s]['pause_ms'],noise=noise,
                           duration_noise=jitter) for i,s in enumerate(STYLES)}


def make(args):
    from vits_voice import Voice, apply_weights, torch
    def save(item,name):
        (args.out/name).write_text(json.dumps(item,indent=2,ensure_ascii=False),encoding='utf8')
    args.out.mkdir(parents=True,exist_ok=args.more or args.edges)
    stats=rhythm(args.data)
    save(stats,'rhythm.json')
    val=rows(args.data,'val')
    save(val,'sentences.json')
    model=Voice(args.base,args.old)
    print('推理设备',model.net.device,'训练集节奏',stats,flush=True)
    def render(name,profile):
        dest=args.out/name
        dest.mkdir()
        model.prosody=profile
        if profile:
            save(profile,name+'/prosody.json')
        began=time.perf_counter()
        for r in val:
            # 组间只改变权重或合成配置；保留上一版试听页 3 句的固定种子。
            seed=42+STYLES.index(r['style']) if r['key'].endswith('_4_09') else 42+int(hashlib.sha256(r['key'].encode()).hexdigest()[:6],16)
            torch.manual_seed(seed)
            buf=model.render(r['text'],r['style'])
            (dest/(r['key']+'.wav')).write_bytes(buf)
        print(name,len(val),round(time.perf_counter()-began,1),flush=True)
    if not (args.more or args.edges):
        render('previous',None)
    else:
        assert json.loads((args.out/'weights.json').read_text(encoding='utf8'))==json.loads((args.new/'adapter.json').read_text(encoding='utf8'))
    model.metadata=apply_weights(model.net,args.new)
    save(model.metadata,'weights.json')
    if args.edges:
        for name,spacing,rate,edge in [
                ('articulate','syllable',(.92,.99,.94),False),
                ('edges','syllable',(.96,1.02,.98),True),
                ('border','joined',(.84,.90,.85),True)]:
            render(name,{s:dict(rate=rate[i],pause_ms=stats[s]['pause_ms'],noise=.42,
                        duration_noise=.12,spacing=spacing,boundary=edge) for i,s in enumerate(STYLES)})
        return
    if args.more:
        for name,spacing,scale,noise,dnoise in [
                ('syllables','syllable',(1.13,1.20,1.14),.44,.16),
                ('pairs','pairs',(.98,1.07,.99),.44,.16),
                ('groups','groups',(.94,1.02,.95),.44,.16),
                ('smooth','joined',(.86,.89,.87),.28,.07),
                ('close','joined',(.88,.92,.89),.38,.10)]:
            render(name,{s:dict(rate=scale[i],pause_ms=stats[s]['pause_ms'],noise=noise,
                        duration_noise=dnoise,spacing=spacing) for i,s in enumerate(STYLES)})
        return
    render('weights_only',None)
    for name,profile in profiles(stats):
        render(name,profile)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--more',action='store_true')
    p.add_argument('--edges',action='store_true')
    p.add_argument('--data',type=Path,default=Path('runs/voice01'))
    p.add_argument('--base',type=Path,default=Path('models/vits-base'))
    p.add_argument('--old',type=Path,default=Path('runs/gpu01_tts/best'))
    p.add_argument('--new',type=Path,default=Path('runs/gpu02_tts/best'))
    p.add_argument('--out',type=Path,default=Path('runs/pace02'))
    make(p.parse_args())
