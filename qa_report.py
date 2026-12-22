"""本次导入的离线质检报告，运行前核对原件、WAV 和导出的训练标签。"""
import csv,hashlib,html,json,wave,statistics
from collections import Counter
from pathlib import Path
from catalog import prompts
root=Path("data")
def read(path):
    return [json.loads(l) for l in path.read_text(encoding='utf8').splitlines() if l.strip()]
rows=read(root/"clips.jsonl")
sources=json.loads((root/'qa/scan.json').read_text(encoding='utf8'))
assert len(sources)==18 and len(rows)==510
assert len({r['sha256'] for r in rows})==len({r['key'] for r in rows})==510
assert all(hashlib.sha256((root/'手机录音'/s['name']).read_bytes()).hexdigest()==s['sha'] for s in sources)
assert all(s['rawsat']==0 for s in sources)
assert {s['sha'] for s in sources}=={r['source_sha256'] for r in rows}
scripts={r['key']:r for r in prompts()}
used={}
for subset in ['train','val','test']:
    for r in read(Path('runs/voice01')/(subset+'.jsonl')):
        assert r['split']==subset and r['key'] not in used
        used[r['key']]=r
labels={'train':'训练','val':'验证','test':'独立测试'}
out=[]
for r in rows:
    k=r['key']
    assert all(scripts[k][f]==r[f] for f in ['text','style','kind','split'])
    path=root/'wav'/(k+'.wav')
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    assert sha==r['sha256'] and not r['fail']
    with wave.open(str(path),'rb') as f:
        assert f.getparams()[:3]==(1,2,16000)
        assert abs(f.getnframes()/16000-r['duration'])<.001
    tag='暂缓' if 'qa_hold' in r else '按实读标注' if 'spoken_text' in r else '保留'
    text=r.get('spoken_text',r['text'])
    if r['kind']=='tts':
        if 'qa_hold' not in r:
            assert used[k]['text']==text and used[k]['split']==r['split']
            assert hashlib.sha256((Path('runs/voice01/wav')/path.name).read_bytes()).hexdigest()==sha
        else:assert k not in used
    out.append([r['part'],r['sentence'],k,'指令' if r['kind']=='asr' else '音色',r['style'],labels[r['split']],tag,r['text'],text if tag!='暂缓' else '',r.get('qa_hold',''),r['start_sec'],r['end_sec'],r['duration'],r['peak_db'],r['rms_db'],sha])
assert len(used)==262
with (root/'逐句质检.csv').open('w',newline='',encoding='utf-8-sig') as f:
    w=csv.writer(f)
    w.writerow('组号 序号 文件编号 类别 语气或轮次 用途 处理 原稿 采用文本 待复核原因 起点秒 终点秒 时长秒 峰值dBFS 均方根dBFS SHA256'.split())
    w.writerows(out)
pilot=[r for k,r in scripts.items() if k not in {v['key'] for v in rows}]
assert len(pilot)==6
def dur(sec):
    return f'{int(round(sec))//60} 分 {int(round(sec))%60:02} 秒'
total=dur(sum(s['duration'] for s in sources))
cut=dur(sum(r['duration'] for r in rows))
p=max(r['peak_db'] for r in rows)
median=statistics.median(r['rms_db'] for r in rows)
def section(group):
    result=''
    for r in rows:
        if group not in r:continue
        label=r['part']+' 组 · '+str(r['sentence']).zfill(2)+'　'+r['style']
        detail=html.escape(r.get('qa_hold','原稿为「'+r['text']+'」'))
        result+=f'''<article><div><small>{label}</small><h3>{html.escape(r.get('spoken_text',r['text']))}</h3><span>{detail}</span></div>
        <audio controls preload="none" src="wav/{r["key"]}.wav"></audio></article>'''
    return result
missing=''.join(f"<p><small>{r['style']}</small>　{r['text']}</p>" for r in pilot)
page=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>录音复核 · 声台</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f6f5ef;color:#192c28;font:16px/1.7 "Microsoft YaHei",sans-serif}}
main{{width:min(920px,92%);margin:36px auto 84px}}header,section,details{{padding:clamp(16px,4vw,32px);margin:18px 0;background:#fff;border:1px solid #dadfd8;border-radius:16px}}
header{{background:#143d38;color:#fafbf5}}h1{{font-size:clamp(26px,5vw,38px);line-height:1.3;margin:.4em 0}}h2,summary{{font-size:20px;font-weight:700;margin:0}}
summary{{cursor:pointer}}h3{{margin:3px 0;font-size:17px}}span,p{{font-size:14px;color:#54645f}}header p,header a{{color:#d8eee4}}article{{display:flex;align-items:center;justify-content:space-between;gap:16px;border-top:1px solid #e6e9e3;padding:17px 0}}article:last-child{{padding-bottom:0}}
small{{color:#17664f;font-weight:600}}audio{{width:min(100%,255px);height:42px;flex-shrink:0}}table{{width:100%;font-size:14px;border-collapse:collapse;text-align:left}}td,th{{padding:8px 3px;border-bottom:1px solid #e6e9e3}}
@media(max-width:720px){{article{{display:block}}audio{{margin-top:12px;width:100%}}}}
</style><main><header>声台　/　手机录音　01 — 18
<h1>510 句已分好，8 句暂缓使用</h1>
<p>18 份原录音共 {total}，分句后共 {cut}。已保留原件。本页从本机读取音频。</p>
<a href="逐句质检.csv">下载逐句明细</a></header>
<section><h2>本次可用的 502 句</h2>
<table><tr><th>类别</th><th>训练</th><th>验证</th><th>独立测试</th><th>合计</th></tr>
<tr><td>指令识别</td><td>168</td><td>24</td><td>48</td><td>240</td></tr>
<tr><td>音色合成</td><td>229</td><td>15</td><td>18</td><td>262</td></tr></table>
<p>源文件均为 48 kHz，解码后未检出峰值达到满幅 99.9% 的采样点。分句统一为 16 kHz、单声道、16 位 PCM。最高峰值 {p} dBFS，整句均方根电平中位数 {median:.1f} dBFS。未做强降噪或逐句增益调整。</p>
<p>全部片段经过电平、长度、重复文件与自动转写检查，疑点另行抽听。部分句间可听见轻微碰触声。上述数字不代表主观评分，也不保证每个字都正确。</p></section>
<section><h2>8 句待复核</h2><p>均为音色训练句，未加入本轮训练。下方显示提词稿原文，可直接播放核对。暂时不用补录。</p>{section('qa_hold')}</section>
<details><summary>24 句按实际读法调整了标注</summary><p>上方是采用文本，下方保留原稿。音频内容没有改字。</p>{section('spoken_text')}</details>
<details><summary>00 组的 6 句试录尚未收到</summary><p>不影响当前训练。若想录齐项目清单，可以另录这一组。</p>{missing}</details>
<script>document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>{{if(a!==e.target)a.pause()}}),true)</script></main></html>'''
(root/'录音质检.html').write_text(page,encoding='utf8')
print(total,cut,p,median,Counter((r['kind'],r['split']) for r in rows if 'qa_hold' not in r))
print('原始电平低位范围',min(s['low'] for s in sources),max(s['low'] for s in sources))
