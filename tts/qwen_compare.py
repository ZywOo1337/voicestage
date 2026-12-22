"""生成原声、VITS+OpenVoice、千问 LoRA 验证集试听页。"""
from pathlib import Path
import json
from tts.voice_report import media
from vits_data import STYLES

ROOT=Path('runs/qwen')


def report(name='lora01',split='val'):
    folder=ROOT/split
    new=folder/name
    old=Path('runs/voice04/val/checked' if split=='val' else 'runs/voice04/test/best')
    rows=[json.loads(line) for line in (Path('runs/voice01')/(split+'.jsonl')).read_text(encoding='utf8').splitlines()]
    tracks={s:[] for s in STYLES}
    for r in rows:
        assert r['split']==split
        f=r['key']+'.wav'
        tracks[r['style']].append(dict(text=r['text'],tracks=[media(p/f) for p in (Path('runs/voice01/wav'),old,new)]))
    def read(path):
        return json.loads(path.with_suffix('.json').read_text(encoding='utf8'))['all']
    a,b,c=read(old),read(new),read(ROOT/'val/base')
    template=Path('tts/compare.html').read_text(encoding='utf8')
    template=template.replace('上一版','VITS').replace('新版','千问').replace('第 5 轮','音色转换').replace('第 __EPOCH__ 轮','LoRA 微调')
    stats=''
    for k,title,fmt in [('cosine','对训练原声的声纹相似度','.3f'),('paired','同句声纹相似度','.3f'),('cer','自动转写字错率','.1%'),('timing','平均时长偏差','.1%')]:
        stats+=f'<tr><td>{title}</td><td>{a[k]:{fmt}}</td><td>{b[k]:{fmt}}</td></tr>'
    note=f'同一组验证句上，千问微调前的声纹相似度为 {c["cosine"]:.3f}，自动转写字错率为 {c["cer"]:.1%}。声纹由 CAMPPlus 提取，余弦相似度不能当作真人评分。VITS 使用了 SenseVoice 回听选读，千问按固定种子批量合成。'
    if split=='test':
        note='18 句均未用于千问训练或选模。千问经本机接口逐句合成，VITS 使用上一轮保存的测试音频。CAMPPlus 声纹余弦相似度不能直接换算成克隆百分比。VITS 使用了 SenseVoice 回听选读，千问未使用该步骤。'
        template=template.replace('验证集','测试集').replace('15 句','18 句').replace('这些数据用于调参，不能替代独立测试或音色相似度听评。','本页结果不能替代真人听评。')
    template=template.replace('<p>语音时长','<p>'+note+'语音时长')
    ((ROOT if split=='val' else folder)/'index.html').write_text(template.replace('__STATS__',stats).replace('__DATA__',json.dumps(tracks,ensure_ascii=False).replace('<',r'\u003c')),encoding='utf8')


if __name__=='__main__':
    report()
    if (ROOT/'test/best.json').exists():
        report('best','test')
