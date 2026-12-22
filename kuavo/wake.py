"""Offline endpoint detection. The microphone worker has no robot transport."""
from pathlib import Path
import queue
from collections import deque
import sys

import numpy as np
import sherpa_onnx as sh
from scipy.signal import butter, sosfilt
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from noise_frontend import enhance

RATE = 16000
BLOCK = 512
PREROLL = 5760  # preserve 360 ms before the VAD boundary for initial consonants
HIGH_PASS = butter(2,110,fs=RATE,btype="highpass",output="sos")
WORDS = frozenset(("夸父", "夸富", "夸付", "夸夫", "夸福", "跨服", "跨父", "夸父你好", "你好夸父"))

def detector(wake):
    cfg=sh.VadModelConfig()
    cfg.silero_vad.model=str(Path(__file__).resolve().parents[1]/"models/qa-asr/silero_vad.onnx")
    cfg.silero_vad.threshold=.34 if wake else .39
    cfg.silero_vad.min_speech_duration=.11 if wake else .13
    cfg.silero_vad.min_silence_duration=.32 if wake else .59
    cfg.silero_vad.max_speech_duration=9
    return sh.VoiceActivityDetector(cfg,buffer_size_in_seconds=14)

def route(wake,text,keys):
    if wake:
        # No command, even a valid one, is accepted in the wake phase.
        return dict(ok=text in WORDS,phase="wake",text="夸父" if text in WORDS else "",op="")
    if text in ("取消","算了","不用了","没事","停止"):
        return dict(ok=False,phase="cancel",text="取消",op="")
    return dict(ok=text in keys,phase="command",op=keys.get(text,""),text=text)

def speech_input(x):
    x=np.asarray(x,dtype=np.float32)
    if x.size<2080 or not np.isfinite(x).all():return None
    peak=float(np.max(np.abs(x)))
    if peak<.002:return None
    clean=enhance(x)
    peak=float(np.max(np.abs(clean)))
    if peak<.001:return None
    return np.pad(clean*min(36.,.64/peak),(480,1600))

def manual_input(x):
    return speech_input(sosfilt(HIGH_PASS,x))

def confirmation(op,text):
    from agent import MOTIONS
    if text in ("取消","不确认","停止","算了","不用了","不执行"):
        return dict(ok=False,phase="cancel",text=text,op="")
    # The pending action is set by the desktop, never inferred from this reply.
    ok=op in MOTIONS and text=="确认"
    return dict(ok=ok,phase="confirm",text=text,op=op if ok else "")

def listen_blocks(blocks,wake,decode,keys,notice=None,confirm_op=None):
    vad=detector(wake)
    count=0
    buf=deque(maxlen=315)
    state=np.zeros((len(HIGH_PASS),2))
    for block in blocks:
        count+=len(block)
        if confirm_op is not None and count>5*RATE:break
        filtered,state=sosfilt(HIGH_PASS,block,zi=state)
        filtered=filtered.astype(np.float32)
        buf.append(filtered)
        vad.accept_waveform(np.clip(filtered*3,-1,1))
        while not vad.empty():
            seg=vad.front
            n=len(seg.samples)
            start=int(seg.start)
            vad.pop()
            if n<.11*RATE or n>(2.4 if wake else 6.5)*RATE:continue
            recent=np.concatenate(buf)
            offset=start-(count-len(recent))
            if offset<0 or offset+n>len(recent):continue
            x=speech_input(recent[max(0,offset-PREROLL):offset+n+2240])
            if x is None:
                if confirm_op is not None:return confirmation(confirm_op,"")
                continue
            text=decode(x)
            if confirm_op is not None:return confirmation(confirm_op,text)
            result=route(wake,text,keys)
            if wake and result["ok"]:return result
            if wake and notice and text:notice(dict(phase="miss"))
            if not wake and result["text"]:return result
        if not wake and count>=RATE*(12 if vad.is_speech_detected() else 8):
            break
    return dict(ok=False,phase="timeout",text="",op="")

def devices():
    import sounddevice as sd
    return [{"id":i,"name":d["name"]} for i,d in enumerate(sd.query_devices())
            if d["max_input_channels"] and d["hostapi"]==sd.default.hostapi and "映射器" not in d["name"]]

def capture(wake,decode,keys,ready,device=None,confirm_op=None):
    import sounddevice as sd
    q=queue.Queue(maxsize=80)
    error=[]
    def callback(data,frames,timing,status):
        if status.input_overflow:error.append(True)
        try:q.put_nowait(data[:,0].copy())
        except queue.Full:error.append(True)
    def blocks():
        peak=0.
        count=0
        while True:
            if error:raise RuntimeError("麦克风输入中断，请检查设备")
            try:buf=q.get(timeout=2)
            except queue.Empty:raise RuntimeError("没有收到麦克风数据")
            peak=max(peak,float(np.max(np.abs(buf))))
            count+=1
            if count%6==0:
                ready(dict(phase="level",value=int(min(100,peak**.5*165))))
                peak=0.
            yield buf
    with sd.InputStream(samplerate=RATE,blocksize=BLOCK,channels=1,dtype='float32',callback=callback,device=device) as stream:
        ready(dict(phase="listening",device=sd.query_devices(stream.device)["name"]))
        result=listen_blocks(blocks(),wake,decode,keys,ready,confirm_op)
        if error:raise RuntimeError("收音中断")
        return result

def replay(wake,decode,keys,ready,device=None,confirm_op=None):
    """Only invoked by the isolated desktop self-test. Never opens a microphone."""
    import soundfile as sf
    from scipy.signal import resample_poly
    path=Path(__file__).resolve().parents[1]/"runs/kuavo/唤醒测试"/("call.wav" if wake else "query.wav")
    if confirm_op is not None:
        if confirm_op!="wave":raise ValueError("unexpected test request")
        path=path.parent/"确认回放"/"yes.wav"
    elif not wake and "--confirm-test" in sys.argv:
        path=path.parents[1]/"wave.wav"
    x,sr=sf.read(path)
    x=np.pad(resample_poly(x,RATE,sr),(7200,18000)).astype("float32")
    ready(dict(phase="listening",device="离线回放测试"))
    return listen_blocks((x[i:i+BLOCK] for i in range(0,len(x)-BLOCK+1,BLOCK)),wake,decode,keys,confirm_op=confirm_op)
