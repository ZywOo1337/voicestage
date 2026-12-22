"""用同一组 VITS 验证音频检查不同转换强度。"""
import hashlib
import json
from pathlib import Path
import wave
import torch
from tts.color import Color, STYLES, read_wav
from tts.check_timbre import listing
import shutil

if __name__=='__main__':
    torch.set_num_threads(4)
    root = Path('runs/voice04')
    folder = root/'val'
    color = Color(folder=root/'ref')
    if not (folder/'previous').exists():
        shutil.copytree('runs/voice03/val/previous',folder/'previous')
    for name,k,tau in [('full',1,.3),('extra',1.25,.2),('mild',.8,.1)]:
        color.config = {s:dict(strength=k,tau=tau) for s in STYLES}
        shutil.copytree('runs/voice02/best',root/name)
        shutil.copy(root/'ref/references.safetensors',root/name)
        (root/name/'color.json').write_text(json.dumps(color.config,ensure_ascii=False,indent=2),encoding='utf8')
        dest = folder/name
        dest.mkdir(exist_ok=False)
        for r in listing(Path('runs/voice01'),'val'):
            f = r['key']+'.wav'
            x = read_wav(folder/'previous'/f)
            torch.manual_seed(42+int(hashlib.sha256(r['text'].encode()).hexdigest()[:6],16))
            y = color.convert(x,r['style'])
            with wave.open(str(dest/f),'wb') as w:
                w.setparams((1,2,16000,0,'NONE',''))
                w.writeframes((y*32767).astype('<i2').tobytes())
        print(name,flush=True)
