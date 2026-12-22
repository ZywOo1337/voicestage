"""合并两种模型的同句样本、盲听投票及客观指标，生成可离线使用的网页。"""
from pathlib import Path
import json
from statistics import mean, median

from tts.check_timbre import read, listing
from tts.voice_report import media
from vits_data import STYLES

DATA=Path('runs/voice01')
ROOT=Path('runs/qwen17')
CSS="""
#ratings{border-top:1px solid var(--line);padding:14px 0 20px}
.vote,.result{display:flex;align-items:center;gap:9px;margin:8px 0}
.vote b{min-width:104px}
#ratings button{padding:5px 14px;border:1px solid #bacac2;border-radius:8px;background:#fff}
#ratings [aria-pressed=true],#ratings #reveal{background:var(--ink);color:white}
#ratings button:disabled{cursor:default}
#score{white-space:pre-line;color:var(--muted);font-size:14px}
.result{justify-content:space-between;margin-top:16px}
#reveal{flex-shrink:0}
.controls{margin-bottom:18px}
article:last-child{background:white;border-color:var(--line)}
@media(max-width:540px){
 .vote{gap:5px;font-size:14px}.vote b{min-width:84px}
 #ratings button{padding:6px 10px}
 #score{font-size:12px}
 .result{flex-wrap:wrap}
}
"""
VOTES='<section id="ratings">'
for key,title in [('tone','更像本人'),('flow','更自然')]:
    VOTES+=f'<div class="vote" data-key="{key}" role="group" aria-label="{title}"><b>{title}</b>'
    VOTES+='<button value="1">A</button><button value="2">B</button><button value="0">差不多</button></div>'
VOTES+='<div class="result"><span id="score" aria-live="polite"></span><button id="reveal">揭晓结果</button></div></section>'


def report(split):
    folder=ROOT/split
    rows=listing(DATA,split)
    keys=[r['key'] for r in rows]
    tracks={style:[] for style in STYLES}
    for r in rows:
        tracks[r['style']].append(dict(text=r['text'],tracks=[
            media(d/(r['key']+'.wav')) for d in [DATA/'wav',folder/'previous',folder/'best']]))
    results=[]
    for name in ['previous','best']:
        measurement=read(folder/(name+'.json'))
        speed=read(folder/name/'speed.json')
        times=speed['timings']
        assert keys==[v['key'] for v in times]==[v['key'] for v in measurement['detail']]
        info=measurement['all'].copy()
        info.update(epoch=speed['epoch'],mean=mean(v['seconds'] for v in times),
            median=median(v['seconds'] for v in times),
            rtf=sum(v['seconds'] for v in times)/sum(v['duration'] for v in times),
            peak=speed['peak_mib'])
        results.append(info)
        print(split,speed['model'],info)
    a,b=results
    stats=''
    for key,title,fmt in [
            ('cosine','与训练原声的声纹相似度','.3f'),('paired','与同句原声的声纹相似度','.3f'),
            ('cer','自动转写字错率','.2%'),('timing','平均时长偏差','.1%'),
            ('mean','平均合成耗时（秒 / 句）','.2f'),('rtf','实时率（耗时 / 音频长度）','.2f'),
            ('peak','推理峰值显存（MiB）','d')]:
        stats+=f'<tr><td>{title}</td><td>{a[key]:{fmt}}</td><td>{b[key]:{fmt}}</td></tr>'
    label='测试集' if split=='test' else '验证集'
    note=('两版都用相同的训练录音、语气和逐句随机种子。CAMPPlus 提取声纹，训练原声取每种语气各十句，'
          '余弦相似度越高表示声纹越接近。合成耗时为 RTX 4060 Laptop 预热后逐句测量，不含磁盘缓存、'
          '加载和播放。显存按 PyTorch 分配峰值统计。')
    template=Path('tts/compare.html').read_text(encoding='utf8')
    template=template.replace('朗读对照','千问盲听').replace('上一版','0.6B').replace('新版','1.7B')
    template=template.replace('第 5 轮',f'LoRA 第 {a["epoch"]} 轮').replace('第 __EPOCH__ 轮',f'LoRA 第 {b["epoch"]} 轮')
    template=template.replace('验证集',label).replace('15 句',f'{len(rows)} 句')
    if split=='test':
        template=template.replace('这些数据用于调参，不能替代独立测试或音色相似度听评。','这批句子未参与微调，模型轮次由验证损失确定。')
    template=template.replace('点击波形可定位，切换句子可听更多样本。','每句单独打乱 A、B 顺序。听完后可在下方投票。')
    template=template.replace('</style>',CSS+'</style>').replace('<details>',VOTES+'<details id="metrics" hidden>')
    template=template.replace('<p>语音时长','<p>'+note+'语音时长').replace('/* before-first-show */',Path('tts/qwen_blind.js').read_text(encoding='utf-8-sig'))
    page=template.replace('__STATS__',stats).replace('__DATA__',json.dumps(tracks,ensure_ascii=False).replace('<',r'\u003c'))
    (folder/'index.html').write_text(page,encoding='utf8')


if __name__=='__main__':
    report('test')
    report('val')
