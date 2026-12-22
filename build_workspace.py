"""Assemble the private desktop assets without introducing a browser bundler."""
from pathlib import Path

WEB=Path(__file__).resolve().parent/'web'
def update(target,marker,fragment):
    path=WEB/target
    before,after=('<!-- ',' -->') if path.suffix=='.html' else ('/* ',' */')
    start,end=before+marker+after,before+'/'+marker+after
    text=path.read_text(encoding='utf8')
    assert text.count(start)==1 and text.count(end)==1, target
    content=(WEB/'workspace'/fragment).read_text(encoding='utf-8-sig').strip()
    for ext in ('html','js','css'):
        marker='@assistant.'+ext+'@'
        if marker in content:
            content=content.replace(marker,(WEB/'workspace'/('assistant.'+ext)).read_text(encoding='utf-8-sig').strip())
    output=text.split(start)[0]+start+'\n'+content+'\n'+end+text.split(end)[1]
    path.write_text(output,encoding='utf8')

if __name__=='__main__':
    update('index.html','WORKSPACE','shell.html')
    update('index.html','TRANSPORT','player.html')
    update('control.js','WORKSPACE','workspace.js')
    update('style.css','WORKSPACE','workspace.css')
