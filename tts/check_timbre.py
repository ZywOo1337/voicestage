"""同句同种子合成，另用中文 CAMPPlus 和 SenseVoice 分别检查音色和读音。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import numpy as np
from tts.prosody import read_wav, timing
from vits_data import STYLES


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def listing(data,split):
    rows = [json.loads(line) for line in (data/(split+'.jsonl')).read_text(encoding='utf8').splitlines()]
    if not all(r['split']==split and r['kind']=='tts' for r in rows):
        raise ValueError(split)
    return rows


def render(args,rows,folder):
    import torch
    from vits_voice import Voice
    for name in args.names:
        source = Path('runs/voice02/best') if name=='previous' else args.root/name
        voice = Voice('models/vits-base',source)
        if not voice.tuned or not voice.prosody:
            raise ValueError(source)
        dest = folder/name
        dest.mkdir(parents=True,exist_ok=False)
        for r in rows:
            key = r['key']
            seed = STYLES.index(r['style']) if key.endswith('_4_09') else int(hashlib.sha256(key.encode()).hexdigest()[:6],16)
            torch.manual_seed(42+seed)
            (dest/(key+'.wav')).write_bytes(voice.render(r['text'],r['style']))
        print(name,voice.net.device,len(rows),flush=True)
        del voice


def measure(args,rows,folder):
    import sherpa_onnx as s
    from rapidfuzz.distance import Levenshtein
    from tts.measure_voice import transcription
    decode = transcription()
    cfg = s.SpeakerEmbeddingExtractorConfig(model='models/voice-qa/campplus.onnx',num_threads=3)
    encoder = s.SpeakerEmbeddingExtractor(cfg)

    def unit(v):
        norm = np.linalg.norm(v)
        if not np.isfinite(norm) or norm<1e-8:
            raise ValueError('无效声纹')
        return v/norm

    def embedding(x):
        stream = encoder.create_stream()
        stream.accept_waveform(16000,x)
        stream.input_finished()
        return unit(np.asarray(encoder.compute(stream)))

    def original(r):
        return read_wav(args.data/'wav'/(r['key']+'.wav'))

    tr = listing(args.data,'train')
    if {r['text'] for r in tr} & {r['text'] for r in rows}:
        raise ValueError('训练与评测文本重复')
    refs = [r for style in STYLES for r in [v for v in tr if v['style']==style][:10]]
    target = unit(np.mean([embedding(original(r)) for r in refs],axis=0))
    originals = [(embedding(original(r)),timing(original(r))[0]) for r in rows]
    for name in ['recorded',*args.names]:
        detail = []
        for r,(ref,span) in zip(rows,originals):
            key = r['key']
            x = original(r) if name=='recorded' else read_wav(folder/name/(key+'.wav'))
            emb = embedding(x)
            hyp = re.sub('[^一-龥]','',decode(x))
            text = re.sub('[^一-龥]','',r['text'])
            detail.append(dict(key=key,style=r['style'],cosine=float(emb@target),paired=float(emb@ref),
                               text=text,hyp=hyp,edits=Levenshtein.distance(text,hyp),chars=len(text),
                               timing=abs(timing(x)[0]/span-1),peak=float(np.abs(x).max())))
        def stats(block):
            result = {k:float(np.mean([r[k] for r in block])) for k in ('cosine','paired','timing')}
            result.update(edits=sum(r['edits'] for r in block),chars=sum(r['chars'] for r in block))
            result['cer'] = result['edits']/result['chars']
            return result
        summary = dict(all=stats(detail),styles={style:stats([r for r in detail if r['style']==style]) for style in STYLES},
                       refs=[r['key'] for r in refs],detail=detail)
        (folder/(name+'.json')).write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
        print(name,summary['all'],flush=True)


def report(args,rows,folder):
    from tts.voice_report import media
    name, = args.names
    old,new = [read(folder/(v+'.json'))['all'] for v in ('previous',name)]
    tracks = {style:[] for style in STYLES}
    for r in rows:
        clips = [media(d/(r['key']+'.wav')) for d in (args.data/'wav',folder/'previous',folder/name)]
        tracks[r['style']].append(dict(text=r['text'],tracks=clips))
    stats = ''
    for k,label,fmt in [('cosine','声纹与训练原声的余弦相似度','.3f'),('paired','与同句原声的余弦相似度','.3f'),
                        ('cer','自动转写字错率','.1%'),('timing','平均时长偏差','.1%')]:
        stats += f'<tr><td>{label}</td><td>{old[k]:{fmt}}</td><td>{new[k]:{fmt}}</td></tr>'
    template = Path(__file__).with_name('compare.html').read_text(encoding='utf8')
    label = '验证集' if args.split=='val' else '测试集'
    note = '声纹由 CAMPPlus 提取，训练原声取三种语气各十条的平均声纹。余弦相似度越高表示模型测得的声纹越接近，不能直接当作真人听感评分。'
    template = template.replace('第 5 轮','第 9 轮').replace('__EPOCH__',str(read(args.root/name/'adapter.json')['total_epochs']))
    if (args.root/name/'color.json').is_file():
        template = template.replace("['上一版','第 9 轮'", "['上一版','微调 VITS'").replace("['新版','第 9 轮'", "['新版','音色转换'")
    if (args.root/name/'color.json').is_file() and any(c.get('retry') for c in read(args.root/name/'color.json').values()):
        note += '新版用 SenseVoice 对照待播报文字选读法，最多重读两次。字错率来自同一个识别器，只反映系统内部检查结果。'
    template = template.replace('验证集',label).replace('15 句',f'{len(rows)} 句').replace('<p>语音时长','<p>'+note+'语音时长')
    if args.split=='test':
        template = template.replace('这些数据用于调参，不能替代独立测试或音色相似度听评。','此处使用留出的测试文本，未用这些句子选模型。')
    page = template.replace('__STATS__',stats).replace('__DATA__',json.dumps(tracks,ensure_ascii=False).replace('<',r'\u003c'))
    (folder/'index.html').write_text(page,encoding='utf8')


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('mode',choices=['render','measure','report'])
    p.add_argument('names',nargs='+')
    p.add_argument('--root',type=Path,default=Path('runs/voice03'))
    p.add_argument('--data',type=Path,default=Path('runs/voice01'))
    p.add_argument('--split',choices=['val','test'],default='val')
    args = p.parse_args()
    if args.split=='test' and set(args.names)-{'previous','best'}:
        p.error('测试集只做最终对照')
    folder = args.root/args.split
    globals()[args.mode](args,listing(args.data,args.split),folder)
