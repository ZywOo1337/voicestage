"""答辩专用。主控端处理录音，只给已配对的展示终端发送图形数据和字幕。"""
import asyncio
import base64
import json
import time
from pathlib import Path
import numpy as np
from aiohttp import web, WSMsgType
from records import decode

SAMPLE = Path(__file__).resolve().parent/'data/wav/a08_01.wav'


def describe(x):
    # 16 kHz，32 ms Hann 窗。统一将 0–8 kHz 的线性幅度压缩成 64 行。
    duration = len(x)/16000
    start = np.linspace(0,len(x)-512,144).astype(int)
    frame = x[start[:,None]+np.arange(512)]
    mag = np.abs(np.fft.rfft(frame*np.hanning(512),axis=1))[:,:256].reshape(144,64,4).max(2)
    db = np.clip((20*np.log10((mag+1e-7)/(mag.max()+1e-7))+65)*255/65,0,255)
    peaks = [round(float(np.max(np.abs(seg)))*255) for seg in np.array_split(x,320)]
    return dict(duration=round(duration,3), peaks=peaks,
                gram=base64.b64encode(db.astype('u1').tobytes()).decode())


class Show:
    def __init__(self, peers):
        self.peers=peers
        self.director=None
        self.last=None
        self.baseline=None
        self.busy=asyncio.Lock()

    async def push(self, role):
        peer=self.peers.get(role)
        if not peer or peer.closed:
            return
        data=self.last
        if role=='phone' and data:
            data={key:data.get(key) for key in ('page','snr','rest','closed','line','status')}
        try:
            await peer.send_json({'stage':data})
        except ConnectionError:
            pass

    async def cue(self, role, cue):
        # 手机只交给讲者一个待念的短句，不能直接触发合成。
        if self.director is None or not isinstance(cue,dict):
            return
        name=cue.get('name')
        value=cue.get('value')
        if name=='phrase':
            if role!='phone' or not isinstance(value,str) or not 1<=len(value.strip())<=36:
                return
        elif name=='noise':
            if type(value)!=int or not -10<=value<=20:
                return
        elif name=='jump':
            if type(value)!=int or not 0<=value<=5:
                return
        elif name=='seek':
            if type(value) not in (int,float) or not 0<=value<1:
                return
        elif name=='view':
            if type(value)!=int or value not in (0,1,2):
                return
        elif name not in ('next','prev','first','toggle'):
            return
        if not self.director.closed:
            await self.director.send_json(dict(source=role,name=name,value=value))

    async def project(self, req):
        if self.director is not None:
            raise web.HTTPConflict(text='已有一位讲者在投屏。')
        ws=web.WebSocketResponse(max_msg_size=65536, heartbeat=8)
        self.director=ws
        try:
            await ws.prepare(req)
            async for msg in ws:
                if msg.type!=WSMsgType.TEXT:
                    break
                data=json.loads(msg.data)
                if not isinstance(data,dict) or data.get('page') not in range(6):
                    break
                self.last=data
                await asyncio.gather(*(self.push(role) for role in list(self.peers)))
        finally:
            self.director=None
            self.last=None
            await asyncio.gather(*(self.push(role) for role in list(self.peers)))
        return ws

    def compare(self, x, engine):
        from speech import Recognizer
        if self.baseline is None:
            self.baseline=Recognizer(SAMPLE.parents[2]/'models/base',cpu_only=True)
        return [model(x) or '未识别' for model in (self.baseline,engine)]

    async def analysis(self, req, engine):
        x=decode(await req.read())
        if np.max(np.abs(x))<.005:
            raise web.HTTPBadRequest(text='声音太轻，请靠近麦克风再录一次。')
        if req.query.get('compare')!='1':
            return web.json_response(describe(x))
        if not engine:
            raise web.HTTPServiceUnavailable(text='识别模型加载中，请稍后再试。')
        if self.busy.locked():
            raise web.HTTPConflict(text='上一组识别尚未结束，请稍后重试。')
        async with self.busy:
            start=time.perf_counter()
            results=await asyncio.to_thread(self.compare,x,engine)
            return web.json_response(dict(words=results,ms=round((time.perf_counter()-start)*1000)))
