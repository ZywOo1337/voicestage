"""按标点合成与训练录音节奏统计。输入和输出都是单声道 16 kHz。"""
import re
import wave
import numpy as np

RATE = 16000


def phrases(text, pause_ms):
    units = []
    parts = re.split(r'([，,。！？!?；;：:、…\n]+)', text)
    for i, part in enumerate(parts[::2]):
        part = part.strip()
        if not re.search(r'[\u4e00-\u9fff0-9]|ipad|iphone|wifi',part,re.I):
            continue
        after = parts[2*i+1] if 2*i+1 < len(parts) else ''
        gap = pause_ms
        if re.search(r'[。！？!?；;…\n]',after):
            gap = min(pause_ms+120,600)
        elif '、' in after:
            gap = round(pause_ms*.45)
        if len(part) <= 3:
            gap = min(gap,200)
        units.append((part,int(gap)))
    if not units:
        raise ValueError("没有可朗读的中文")
    if len(units)>12:
        raise ValueError("分句太多，请缩短反馈")
    units[-1] = (units[-1][0],0)
    return units


def read_wav(path):
    with wave.open(str(path)) as f:
        if f.getparams()[:3]!=(1,2,RATE):
            raise ValueError("需要 16 kHz 单声道 16 位音频")
        return np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.float32)/32768


def voiced(x,threshold=34):
    frames = x[:len(x)//160*160].reshape(-1,160)
    rms = np.sqrt(np.mean(frames**2,axis=1)+1e-12)
    active = np.flatnonzero(rms>max(.003,rms.max(initial=0)*10**(-threshold/20)))
    if not len(active) or not np.isfinite(x).all():
        raise ValueError("未找到有效语音")
    return active


def timing(x):
    # 只统计首尾有声帧之间的跨度，忽略录音开关的留白。
    a = voiced(x)
    span = (a[-1]-a[0]+1)*.01
    gaps = np.diff(a)-1
    return float(span),[float(g*.01) for g in gaps if g>=17]


def join_clips(chunks):
    output = []
    for i,(x,pause) in enumerate(chunks):
        a = voiced(x,40)
        # 保留轻辅音，短淡入淡出仅处理边界。
        first = max(0,int(a[0])*160-800)
        last = min(len(x),int(a[-1]+1)*160+880)
        clip = x[first:last].copy()
        length = min(64,len(clip)//4)
        if length:
            edge = np.linspace(0,1,length,dtype=np.float32)
            clip[:length]*=edge
            clip[-length:]*=edge[::-1]
        target = .088
        gain = min(1.5, .90/max(abs(clip)), target/max(.001,np.sqrt(np.mean(clip**2))))
        output.append(clip*gain)
        if pause:
            output.append(np.zeros(max(0,16*pause-1680),dtype=np.float32))
    return np.concatenate(output).astype(np.float32)


def adjust_tempo(x,factor):
    """使用 FFmpeg atempo 调整时长，保留采样率和基频，首尾加短保护区。"""
    if factor==1 or len(x)<3600:
        return x
    import av
    if not .9 <= factor <= 1.30:
        raise ValueError("语速调整系数超出范围")
    graph=av.filter.Graph()
    src=graph.add_abuffer(sample_rate=RATE,format="flt",layout="mono")
    tempo=graph.add("atempo",str(factor))
    sink=graph.add("abuffersink")
    src.link_to(tempo)
    tempo.link_to(sink)
    graph.configure()
    frame=av.AudioFrame.from_ndarray(np.pad(x,(480,1200))[None,:],format="flt",layout="mono")
    frame.sample_rate=RATE
    frame.pts=0
    src.push(frame)
    src.push(None)
    values=[]
    while True:
        try:
            values.append(sink.pull().to_ndarray().ravel())
        except av.error.EOFError:
            break
    y=np.concatenate(values)
    active=voiced(y,40)
    return y[max(0,active[0]*160-800):active[-1]*160+1120]
