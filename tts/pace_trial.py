"""用已合成的验证音频比较时长调整，避免重采样模型随机变量。"""
from pathlib import Path
import json
import wave
import numpy as np
from tts.prosody import read_wav,adjust_tempo


def make(root,source,target,factor):
    out=root/target
    path=root/source
    profile=json.loads((path/'prosody.json').read_text(encoding='utf8'))
    for p in profile.values():
        p['tempo']=factor
    out.mkdir(exist_ok=False)
    (out/'prosody.json').write_text(json.dumps(profile,ensure_ascii=False,indent=2),encoding='utf8')
    for src in path.glob("*.wav"):
        y=adjust_tempo(read_wav(src),factor)
        with wave.open(str(out/src.name),'wb') as w:
            w.setparams((1,2,16000,0,'NONE',''))
            w.writeframes((np.clip(y,-1,1)*32767).astype('<i2').tobytes())


if __name__=='__main__':
    for source,name,factor in [('edges','cadence',1.19),('border','cadence2',1.19),('edges','cadence3',1.12),('close','cadence4',1.13)]:
        make(Path('runs/pace02'),source,name,factor)
