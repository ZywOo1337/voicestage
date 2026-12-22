"""把共用舞台打包成主控 HTML 和配对浏览器使用的独立脚本。无需前端构建工具。"""
import json,base64
from pathlib import Path
from tts.voice_evidence import VoiceEvidence
from show_service import SAMPLE, describe
from records import decode
WEB=Path(__file__).resolve().parent/'web'
SRC=WEB/'show'
def read(n):
    return (SRC/n).read_text(encoding='utf-8-sig')
def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':'))
def font(path,name,weight):
    raw=(SRC/path).read_bytes()
    fmt={b'wOF2':'woff2',b'wOFF':'woff',b'OTTO':'otf'}.get(raw[:4],'ttf')
    return f'@font-face{{font-family:{name};font-weight:{weight};font-display:swap;src:url(data:font/{fmt};base64,{base64.b64encode(raw).decode()})}}\n'
def build():
    css=read('base.css')+'\n'+font('Manrope.ttf','Manrope',700)
    for weight in ('500','800'):
        if (SRC/f'Noto{weight}.font').exists():
            css+=font(f'Noto{weight}.font','StageHan',weight)
    css+=read('stage.css')
    common=read('render.js')
    markup=read('stage.html')
    config='const example='+encode(describe(decode(SAMPLE.read_bytes())))+',training='+encode(VoiceEvidence('1.7B').summary)+';\n'
    notice='/*\n'+read('Manrope-OFL.txt')+'\n'+read('NotoSansSC-OFL.txt')+'\n*/\n'
    page='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>声境 · 数字语音处理</title><link rel="icon" href="data:,">
<style>'''+notice+css+'</style></head><body>'+markup+'\n<script>(()=>{\n"use strict";\n'+config+common+'\n'+read('director.js')+'\n})()</script></body></html>'
    remote=notice+'(()=>{\n"use strict";\n'+common+'\n'
    for k,v in {'style':css,'template':markup,'phoneHtml':read('phone.html'),'phoneCss':read('phone.css')}.items():
        remote+='const '+k+'='+encode(v)+';\n'
    (WEB/'show.html').write_text(page,encoding='utf8')
    (WEB/'show-client.js').write_text(remote+read('remote.js')+'\n})()',encoding='utf8')
if __name__=='__main__':
    build()
