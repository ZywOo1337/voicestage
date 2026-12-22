"""Incremental playback of a single, freshly synthesized Qwen reply.
The normal voice path still generates the full utterance with the same prompt.
"""
import asyncio
import struct
import time

import numpy as np
from aiohttp import web


def incremental(voice,text,style,emit):
    import torch
    from tts.qwen_local import synthesize,STYLES
    from vits_data import digits
    import re
    if style not in STYLES or not 0<len(text)<=150:raise ValueError("回执无效")
    text=re.sub('[0-9]+',digits,text.strip())
    if text[-1] not in '。！？，!?':text+=('！' if style=='轻快' else '。')
    codes=[]
    sent=0
    checkpoint=8
    def push(x,n):
        nonlocal sent
        if n<=sent:return
        chunk=x[sent:n]
        if not np.isfinite(chunk).all():raise ValueError("无效的音频数据")
        if sent==0:
            # Keep 40 ms before the first voiced 10 ms frame, dropping only
            # leading model silence. Never cut between streaming packets.
            frames=chunk[:len(chunk)//240*240].reshape(-1,240)
            voiced=np.flatnonzero(np.mean(frames**2,axis=1)>.003**2)
            if len(voiced):chunk=chunk[max(0,voiced[0]-4)*240:]
        pcm=np.floor(np.clip(chunk,-1,.999969)*32768).astype('<i2').tobytes()
        emit(pcm)
        sent=n
    def on_frame(module,args,result):
        nonlocal checkpoint
        c=result.hidden_states[-1]
        if c is None:return
        codes.append(c)
        if len(codes)!=checkpoint:return
        checkpoint+=4 if not sent else 6
        # Re-decode the complete prefix for the causal decoder. Retain 80 ms
        # at each boundary. Never repeat that tail in the next packet.
        waves,sr=voice.api.model.speech_tokenizer.decode([{'audio_codes':torch.cat(codes,dim=0)}])
        x=np.asarray(waves[0],dtype=np.float32).ravel()
        if sr!=24000 or len(x)!=len(codes)*1920:raise ValueError("音频帧长度不符")
        if not sent:
            # A quick but tiny first block can starve the player. Keep at least
            # 450 ms of playable PCM after removing the initial quiet frames.
            preview=x[:-1920].reshape(-1,240)
            voice_at=np.flatnonzero(np.mean(preview**2,axis=1)>.003**2)
            if not len(voice_at) or len(preview)-max(0,voice_at[0]-4)<45:
                checkpoint=len(codes)+2
                return
        push(x*min(1.,.94/np.max(abs(x))),len(x)-1920)

    with voice.lock,torch.inference_mode():
        hook=voice.api.model.talker.register_forward_hook(on_frame)
        try:
            full=synthesize(voice.api,voice.voices,text,style)
        finally:hook.remove()
        if len(full)<sent:raise ValueError("解码长度不符")
        push(full,len(full))
    return len(full)


async def stream(req,voice,tid,text,style,lock,log):
    loop=asyncio.get_running_loop()
    q=asyncio.Queue()
    def generate():
        try:
            incremental(voice,text,style,lambda block:loop.call_soon_threadsafe(q.put_nowait,block))
        finally:loop.call_soon_threadsafe(q.put_nowait,None)
    async with lock:
        start=time.perf_counter()
        job=asyncio.create_task(asyncio.to_thread(generate))
        response=web.StreamResponse(headers={'Content-Type':'application/octet-stream','Cache-Control':'no-store','X-Voice-PCM':'24000'})
        first=None
        chunks=0
        queued=0
        min_buffer=None
        onset=None
        try:
            while True:
                pcm=await q.get()
                if pcm is None:break
                if first is None:
                    first=round((time.perf_counter()-start)*1000)
                    await response.prepare(req)
                    frames=np.frombuffer(pcm,dtype='<i2').reshape(-1,240).astype(np.float32)
                    voiced=np.flatnonzero(np.mean(frames**2,axis=1)>(.003*32768)**2)
                    onset=int(voiced[0])*10 if len(voiced) else None
                else:
                    remaining=first+queued/48-(time.perf_counter()-start)*1000
                    min_buffer=min(remaining,min_buffer) if min_buffer is not None else remaining
                queued+=len(pcm)
                await response.write(struct.pack('<I',len(pcm))+pcm)
                chunks+=1
            await job
            if not chunks:raise web.HTTPServiceUnavailable()
            await response.write(b'\0'*4)
            await response.write_eof()
            return response
        finally:
            # A disconnected player cannot leave a second job using the CUDA graph.
            try:await asyncio.shield(job)
            finally:
                log(dict(task=tid,tts_ms=round((time.perf_counter()-start)*1000),
                         first_pcm_ms=first,pcm_chunks=chunks,lead_ms=onset,
                         min_buffer_ms=round(min_buffer) if min_buffer is not None else None))
