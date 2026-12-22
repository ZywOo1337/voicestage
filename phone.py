"""手机长录音提词、分段与人工校对。局域网只公开无音频的提词稿。"""
from pathlib import Path
from collections import Counter
import asyncio
import hashlib
import io
import json
import os
import secrets
import socket
import threading
import webbrowser
import wave

import av
import numpy as np
import qrcode
from aiohttp import web

from catalog import prompts
from records import decode, inspect_audio, save_clip

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get("VOICE_DATA", ROOT/"data"))
INBOX=DATA/"手机录音"
RATE=16000
PORT=int(os.environ.get("PROMPT_PORT",8766))
LOCAL=f"http://127.0.0.1:{PORT}"
EXT={".m4a",".mp4",".wav",".aac",".mp3",".flac",".caf",".aif",".aiff"}


def plan():
    rows=prompts()
    tts=[r for r in rows if r["kind"]=="tts"]
    asr=[r for r in rows if r["kind"]=="asr"]
    pilot=[tts[i] for i in (0,20,40,240,246,252)]
    parts=[]

    def add(title, lines, note):
        parts.append(dict(code=f"{len(parts):02d}",title=title,lines=lines,note=note))

    add("六句试录",pilot,"先录这一个文件。三种语气各读两句，听清自己的声音后再继续。")
    def round_asr(i):
        note="像平常操作设备一样说话。每次只说一条指令，不加其他词。"
        if i==7: note="验证用。请稍作休息再录，保持平时的说话方式。"
        if i>=8: note="独立测试用。请另选时段录制，不能重复利用前面的录音。"
        add(f"指令 · 第 {i+1} 轮",asr[i*24:i*24+24],note)

    for i in range(8):
        round_asr(i)
    for i in range(2):
        for style,note in [("自然","用平常聊天的声音，语速适中。"),("轻快","带一点笑意，像在跟朋友分享好消息。"),("提醒","突出关键词，像提醒身边的同学。")]:
            all_lines=[r for r in tts if r["split"]=="train" and r["style"]==style]
            selected=[r for r in all_lines[i*40:i*40+40] if r not in pilot]
            add(f"音色 · {style} {i+1}",selected,note+" 需要休息时，可以暂停同一文件再继续录。")
    add("音色 · 验证",[r for r in tts if r["split"]=="val" and r not in pilot],"每五句换一次语气。留作验证，不用于更新模型。")
    round_asr(8)
    round_asr(9)
    add("音色 · 测试",[r for r in tts if r["split"]=="test"],"每六句换一次语气。请另选时段录制，留作独立测试。")
    assert Counter(r["key"] for b in parts for r in b["lines"])==Counter(r["key"] for r in rows)
    return parts


PARTS=plan()


def reader():
    src=(ROOT/"web"/"reader.html").read_text(encoding="utf8")
    return src.replace("__SCRIPT_DATA__", json.dumps(PARTS,ensure_ascii=False).replace("</",r"<\/"))


def read_audio(raw):
    """只读取内存中的单个媒体，转换成单声道 16 kHz。有上限，避免误选整场录音。"""
    try:
        with av.open(io.BytesIO(raw),options={"protocol_whitelist":"pipe"}) as source:
            if not source.streams.audio:
                raise ValueError("文件没有音轨。")
            rs=av.AudioResampler(format="s16",layout="mono",rate=RATE)
            frames=[]
            count=0
            for frame in source.decode(audio=0):
                for block in rs.resample(frame):
                    count+=block.samples
                    if count>12*60*RATE:
                        raise ValueError("单个文件请控制在 12 分钟内，每组录成一个文件。")
                    frames.append(block.to_ndarray().reshape(-1))
            for block in rs.resample(None):
                frames.append(block.to_ndarray().reshape(-1))
            if count<RATE//2:
                raise ValueError("有效录音不足半秒。")
            return np.concatenate(frames).astype(np.float32)/32768
    except av.error.FFmpegError as e:
        raise ValueError("无法解码。请选择语音备忘录导出的原始 M4A 或 WAV 文件。") from e


def intervals(x, gap):
    """以 20ms 帧估计底噪。只按静音分割，绝不为凑条数而硬切。"""
    n=len(x)//320
    energy=10*np.log10(1e-10+(x[:n*320].reshape(n,320)**2).mean(axis=1))
    floor,top=np.percentile(energy,[15,97])
    threshold=max(-53,min(floor+10,top-8),top-32)
    active=np.flatnonzero(energy>=threshold)
    if not len(active):return []
    # 去掉孤立的轻敲声，再按句间停顿分开。
    clusters=[a for a in np.split(active,np.flatnonzero(np.diff(active)>6)+1) if len(a)>=4]
    if not clusters:return []
    runs=np.concatenate(clusters)
    chunks=np.split(runs,np.flatnonzero(np.diff(runs)>round(gap*50))+1)
    return [[round(max(0.,s[0]*.02-.2),3),round(min(len(x)/RATE,(s[-1]+1)*.02+.24),3)]
            for s in chunks if len(s)>=8]


def pack(x):
    buf=io.BytesIO()
    with wave.open(buf,"wb") as out:
        out.setparams((1,2,RATE,0,"NONE",""))
        out.writeframes(np.rint(x*32768).clip(-32768,32767).astype("<i2").tobytes())
    return buf.getvalue()


def prepare(raw, gap):
    x=read_audio(raw)
    cuts=intervals(x,gap)
    return x,cuts


def lan_ip():
    if os.getenv("VOICE_IP"):return os.environ["VOICE_IP"]
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        try:
            s.connect(("1.1.1.1",80))
            return s.getsockname()[0]
        except OSError:return "127.0.0.1"


LAN=lan_ip()
PUBLIC=f"http://{LAN}:{PORT}/"
session={}
lock=asyncio.Lock()


@web.middleware
async def protect(req, handler):
    if req.path!="/" and (req.remote!="127.0.0.1" or req.host!=LOCAL[7:] or
                         req.headers.get("Origin",LOCAL)!=LOCAL or
                         req.headers.get("Sec-Fetch-Site")=="cross-site"):
        raise web.HTTPForbidden()
    try:
        response=await handler(req)
    except (ValueError,KeyError,TypeError,IndexError,OverflowError) as e:
        raise web.HTTPBadRequest(text=str(e))
    response.headers.update({"Cache-Control":"no-store","X-Frame-Options":"DENY",
                             "Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff"})
    return response


async def script(req):
    return web.Response(text=reader(),content_type="text/html")


async def desk(req):
    template=(ROOT/"web"/"import.html").read_text(encoding="utf8")
    return web.Response(text=template.replace("__LINK__",PUBLIC),content_type="text/html")


async def qr(req):
    buf=io.BytesIO()
    qrcode.make(PUBLIC,border=3).save(buf,format="PNG")
    return web.Response(body=buf.getvalue(),content_type="image/png")


def inbox():
    return {p.name:p for p in INBOX.glob("*") if p.suffix.lower() in EXT and p.is_file() and not p.is_symlink()}


async def overview(req):
    return web.json_response(dict(parts=PARTS,files=sorted(inbox()),saved=[p.stem for p in (DATA/"wav").glob("*.wav")]))


async def process(req):
    async with lock:
        filename=req.query.get("name","")
        gap=float(req.query.get("gap","1.15"))
        if not .55<=gap<=2:raise ValueError("停顿阈值超出范围。")
        if filename:
            path=inbox().get(filename)
            if not path or path.stat().st_size>128*1024**2:raise ValueError("找不到文件或大小超过 128 MB。")
            raw=await asyncio.to_thread(path.read_bytes)
        else:
            raw=await req.read()
        x,cuts=await asyncio.to_thread(prepare,raw,gap)
        token=secrets.token_hex(12)
        session.clear()
        session.update(token=token,x=x,sha=hashlib.sha256(raw).hexdigest())
        return web.json_response(dict(token=token,cuts=cuts,duration=len(x)/RATE))


def valid(token):
    if not token or token!=session.get("token"):
        raise web.HTTPConflict(text="当前录音已变化，请重新分析。")


async def audio(req):
    valid(req.query.get("token"))
    return web.Response(body=await asyncio.to_thread(pack,session["x"]),content_type="audio/wav")


async def commit(req):
    body=await req.json()
    async with lock:
        valid(body.get("token"))
        index=body["index"]
        if type(index)!=int or not 0<=index<len(PARTS):raise ValueError("请选择对应分组。")
        lines=PARTS[index]["lines"]
        cuts=body["cuts"]
        if len(cuts)!=len(lines) or body.get("reviewed") is not True:
            raise ValueError("请先核对分句数量和顺序。")
        x=session["x"]
        last=0
        pending=[]
        for i,((start,end),line) in enumerate(zip(cuts,lines,strict=True),1):
            a,b=round(start*RATE),round(end*RATE)
            if not last<=a<b<=len(x)+16 or not .3*RATE<=b-a<=15*RATE:
                raise ValueError(f"第 {i} 句时间异常，需按顺序且不重叠，每段 0.3~15 秒。")
            last=b
            if (DATA/"wav"/(line["key"]+".wav")).exists():continue
            sample=pack(x[a:b])
            stat=inspect_audio(decode(sample),line)
            if stat["fail"]:raise ValueError(f"第 {i} 句："+stat["fail"])
            meta=dict(line,source="phone",source_sha256=session["sha"],part=PARTS[index]["code"],
                      start_sec=start,end_sec=end)
            pending.append((meta,sample))
        # 全组先检查，通过后只补齐缺失项，沿用录音室的格式与台账。
        for meta,sample in pending:
            save_clip(DATA,meta,sample,False)
        return web.json_response(dict(saved=len(pending),skipped=len(lines)-len(pending)))


def create():
    app=web.Application(middlewares=[protect],client_max_size=128*1024**2)
    for endpoint,fn in [("/",script),("/import",desk),("/qr",qr),("/plan",overview),("/audio",audio)]:
        app.router.add_get(endpoint,fn)
    app.router.add_post("/process",process)
    app.router.add_post("/commit",commit)
    return app


def ready(message):
    print(f"电脑导入 {LOCAL}/import    iPad 提词稿 {PUBLIC}",flush=True)
    print("录音时请保留窗口。结束后按 Ctrl+C。",flush=True)
    if not os.environ.get("NO_BROWSER"):
        threading.Thread(target=webbrowser.open,args=(LOCAL+"/import",),daemon=True).start()


if __name__=="__main__":
    import sys
    if os.name=="nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    if "--export" in sys.argv:
        (ROOT/"手机录音提词稿.html").write_text(reader(),encoding="utf8")
    else:
        INBOX.mkdir(exist_ok=True,parents=True)
        if not os.environ.get("NO_BROWSER"):
            import urllib.request
            try:
                direct=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with direct.open(LOCAL+"/import",timeout=1) as response:
                    if "声台 · 手机录音" in response.read(1024).decode("utf8",errors="ignore"):
                        webbrowser.open(LOCAL+"/import")
                        sys.exit(0)
            except OSError:pass
        web.run_app(create(),host=list({LAN,"127.0.0.1"}),port=PORT,print=ready,access_log=None)
