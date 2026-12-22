"""按频率保留 VITS 辅音，使用零相位滤波避免改变声母位置。"""
import numpy as np
from scipy.signal import butter,sosfiltfilt


def blend(x,y,hz):
    n = min(len(x),len(y))
    x,y = x[:n],y[:n]
    low = butter(4,hz,fs=16000,output='sos')
    out = sosfiltfilt(low,y-x)+x
    out *= min(.93/np.max(np.abs(out)),np.linalg.norm(x)/np.linalg.norm(out))
    return out.astype('float32')


if __name__=='__main__':
    import json,shutil,wave
    from pathlib import Path
    from tts.prosody import read_wav
    root = Path('runs/voice04')
    for hz in (1400,2200,3200,900):
        name = 'split'+str(hz)
        shutil.copytree(root/'mild',root/name)
        path = root/name/'color.json'
        cfg = json.loads(path.read_text(encoding='utf8'))
        for v in cfg.values():
            v.update(crossover=hz)
        path.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf8')
        dest = root/'val'/name
        dest.mkdir()
        for path in (root/'val/mild').glob('*.wav'):
            x = read_wav(root/'val/previous'/path.name)
            y = read_wav(path)
            out = blend(x,y,hz)
            with wave.open(str(dest/path.name),'wb') as w:
                w.setparams((1,2,16000,0,'NONE',''))
                w.writeframes((out*32767).astype('<i2').tobytes())
