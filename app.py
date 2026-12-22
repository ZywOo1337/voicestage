"""声台。主控和录音只接受本机访问，局域网终端通过短期配对令牌连接。"""
import asyncio
from functools import lru_cache
import json
import os
from pathlib import Path
import secrets
import socket
import time
import threading
import webbrowser
import urllib.request

from aiohttp import web, WSMsgType
import qrcode
import io

from catalog import COMMANDS, prompts
from show_service import Show, SAMPLE
from records import (decode, inspect_audio, append, get_collection, save_clip, history,
                     export_history, table)

ROOT = Path(__file__).resolve().parent
USE_QWEN = os.getenv("VOICE_ENGINE") == "qwen"
QWEN_SIZE = os.getenv("VOICE_QWEN_SIZE", "0.6B")
QWEN_AB = ROOT/"runs/qwen17/test/index.html"
COMPARISON = ROOT/("runs/qwen/index.html" if USE_QWEN else "runs/voice04/test/index.html")
DATA = Path(os.getenv("VOICE_DATA", ROOT/"data"))
PORT = int(os.getenv("VOICE_PORT", 8765))
LOCAL = f"http://127.0.0.1:{PORT}"
KEYS = {k: secrets.token_urlsafe(20) for k in ("pad", "phone")}
LABEL = {"pad": "平板", "phone": "手机"}
PEERS, WAIT, STATE = {}, {}, {}
RTT = {}
SHOW = Show(PEERS)
LINES = {r["key"]: r for r in prompts()}
BUSY, SYNTH, RECOGNIZING = asyncio.Lock(), asyncio.Lock(), asyncio.Lock()
ENGINE, VOICE = None, None
RECENT, HEARD = {}, {}
EVIDENCE = None
MODEL = "正在加载"
SPEAKER = "正在加载"
PUBLIC = {"/screen.js", "/show-client.js", "/remote.css", "/join/phone", "/join/pad", "/ws"}
PRIVATE = {"/", "/show.html", "/style.css", "/control.js", "/capture.js", "/worklet.js", "/studio.js"}


def lan_address():
    if os.getenv("VOICE_IP"):
        return os.environ["VOICE_IP"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("1.1.1.1", 80))
            return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"


LAN = lan_address()


def link(k):
    return f"http://{LAN}:{PORT}/join/{k}#{KEYS[k]}"


@web.middleware
async def protect(req, handler):
    # 常见的 localhost 入口统一跳到已有的主控源，草稿、麦克风权限只保留一份。
    if req.remote == "127.0.0.1" and req.host.lower() == f"localhost:{PORT}" and req.method == "GET" and req.path == "/":
        raise web.HTTPFound(LOCAL+"/")
    if req.path not in PUBLIC and (
        req.remote != "127.0.0.1" or req.host != LOCAL[7:] or req.headers.get("Origin", LOCAL) != LOCAL
    ):
        raise web.HTTPForbidden()
    result = await handler(req)
    if not result.prepared:
        result.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                               "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"})
    return result


async def static(req):
    name = "index.html" if req.path == "/" else "screen.html" if req.path.startswith("/join/") else req.path[1:]
    # Windows 的系统文件关联有时将 .js 映射为 text/plain。
    mime = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}
    return web.Response(body=(ROOT/"web"/name).read_bytes(), content_type=mime[Path(name).suffix], charset="utf-8")


async def info(req):
    return web.json_response(dict(app="VoiceStage", online=list(PEERS), lan=LAN, model=MODEL, vits=VOICE is not None,
                                  qwenSize=QWEN_SIZE if USE_QWEN else None, qwenAB=USE_QWEN and QWEN_AB.is_file(),
                                  comparison=(USE_QWEN or getattr(VOICE, "color", None) is not None) and COMPARISON.is_file(),
                                  training=EVIDENCE.summary if VOICE and EVIDENCE else None,
                                  stream=USE_QWEN and hasattr(VOICE,"api") and os.getenv("VOICE_STREAM","1")=="1",
                                  rtt={k:v for k,(t,v) in RTT.items() if time.monotonic()-t<12},
                                  speaker=SPEAKER, states=STATE, urls={k: link(k) for k in KEYS}))


async def compare(req):
    if req.path == "/qwen-compare":
        if USE_QWEN and QWEN_AB.is_file():
            return web.FileResponse(QWEN_AB)
        raise web.HTTPNotFound()
    if (not USE_QWEN and getattr(VOICE, "color", None) is None) or not COMPARISON.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(COMPARISON)


async def qr(req):
    buf = io.BytesIO()
    qrcode.make(link(req.match_info["role"]), border=4).save(buf, format="PNG")
    return web.Response(body=buf.getvalue(), content_type="image/png")


async def connect(req):
    ws = web.WebSocketResponse(heartbeat=6, max_msg_size=2048)
    await ws.prepare(req)
    who = None
    try:
        hello = await ws.receive_json(timeout=5)
        role = hello.get("role")
        if role not in KEYS or not secrets.compare_digest(KEYS[role], str(hello.get("key"))):
            await ws.close(code=4003)
            return ws
        if role in PEERS:
            await ws.close(code=4009)
            return ws
        who = role
        PEERS[who] = ws
        await ws.send_json({"ready": True, "now": round(time.time()*1000)})
        if SHOW.last:
            await SHOW.push(who)
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                break
            obj = json.loads(msg.data)
            if type(obj.get("sync")) is int and 0<obj["sync"]<2**53:
                await ws.send_json(dict(sync=obj["sync"],now=round(time.time()*1000)))
                continue
            if type(obj.get("rtt")) is int and 0<=obj["rtt"]<=15000:
                RTT[who]=(time.monotonic(),obj["rtt"])
                continue
            if 'cue' in obj:
                await SHOW.cue(who,obj['cue'])
                continue
            if isinstance(obj.get("state"), str):
                STATE[who] = obj["state"][:48]
            future = WAIT.get((who, obj.get("task")))
            if future and not future.done() and isinstance(obj.get("text"), str):
                future.set_result(dict(ok=obj.get("ok") is True, text=obj["text"][:64],
                                       state=obj["state"][:48] if isinstance(obj.get("state"), str) else ""))
    except (ValueError, TypeError, TimeoutError, AttributeError, ConnectionError):
        pass
    finally:
        if who and PEERS.get(who) is ws:
            del PEERS[who]
            STATE.pop(who, None)
            RTT.pop(who,None)
            for (role, _), f in list(WAIT.items()):
                if role == who and not f.done():
                    f.set_result(dict(ok=False, text="连接中断"))
    return ws


async def dispatch(role, action, tid):
    future = asyncio.get_running_loop().create_future()
    WAIT[role, tid] = future
    start = time.perf_counter()
    try:
        # A late receipt can still arrive after the terminal's execution deadline.
        # Never extend that deadline or retransmit the action.
        async with asyncio.timeout(2.05):
            await PEERS[role].send_json(dict(task=tid, action=action, expires=round(time.time()*1000)+1450))
            result = await future
    except (TimeoutError, ConnectionError, KeyError, RuntimeError):
        result = dict(ok=False, text="未回应，请核对屏幕")
    finally:
        WAIT.pop((role, tid), None)
    return dict(device=role, ms=round((time.perf_counter()-start)*1000), **result)


def log(row):
    append(DATA/"events.jsonl", row)


def remember(store, tid, obj):
    store[tid] = obj
    if len(store) > 30:
        del store[next(iter(store))]


def spoken_feedback(cmd, replies, ok, feedback):
    """只有两端都确认成功时才合并播报。任何失败仍逐端说明。"""
    if not ok:
        return feedback
    if len(replies) == 2:
        return {"begin": "已开始", "break": "已暂停", "return": "已继续",
                "finish": "展示结束"}[cmd["action"]]
    return replies[0]["text"]


def compose(cmd, replies, ok, feedback, body):
    from narration import narrate
    style = "提醒" if not ok else "轻快" if cmd["action"] in ("begin", "finish", "return", "open") else "自然"
    spoken = spoken_feedback(cmd, replies, ok, feedback)
    explain = body.get("explain") is True and cmd["target"] == "pad" and cmd["action"] == "query"
    live = explain or body.get("mode") == "live"
    keynote = next((r.get("state","") for r in replies if r["device"]=="pad" and r.get("state","").startswith("声境")), "")
    if live and ok and keynote and cmd["target"]=="pad":
        spoken = keynote.replace("声境 · ","").replace(" · ","，")+"。"
    elif live and ok:
        spoken, style = narrate(cmd, replies, spoken, style, explain)
    return dict(spoken=spoken, style=style, live=live, explain=explain)


async def preview_feedback(req):
    body = await req.json()
    idx, replies = body.get("id"), body.get("replies")
    if type(idx) != int or not 0 <= idx < len(COMMANDS) or not isinstance(replies, list):
        raise web.HTTPBadRequest()
    cmd = COMMANDS[idx]
    roles = ["pad", "phone"] if cmd["target"] == "both" else [cmd["target"]]
    if len(roles) != len(replies):
        raise web.HTTPBadRequest()
    for role, r in zip(roles, replies):
        if not (isinstance(r, dict) and isinstance(r.get("ok"), bool)
                and isinstance(r.get("state"), str) and len(r["state"]) <= 48
                and isinstance(r.get("text"), str) and len(r["text"]) <= 64):
            raise web.HTTPBadRequest()
        r["device"] = role
    ok = all(r["ok"] for r in replies)
    text = "，".join(LABEL[r["device"]]+r["text"] for r in replies)
    return web.json_response(dict(ok=ok, text=text, **compose(cmd, replies, ok, text, body)))


async def run(req):
    body = await req.json()
    idx = body.get("id")
    if type(idx) != int or not 0 <= idx < len(COMMANDS):
        raise web.HTTPBadRequest()
    if BUSY.locked():
        raise web.HTTPConflict(text="上一条任务尚未结束。")
    async with BUSY:
        cmd = COMMANDS[idx]
        roles = list(KEYS) if cmd["target"] == "both" else [cmd["target"]]
        missing = [LABEL[k] for k in roles if k not in PEERS]
        tid = body.get("task") or secrets.token_hex(8)
        speech = HEARD.pop(tid, None)
        if body.get("task") and (not speech or speech["id"] != idx):
            raise web.HTTPConflict(text="这条语音任务已过期，请重新说一次。")
        replies = []
        if missing:
            feedback = "、".join(missing)+"未连接"
        else:
            replies = await asyncio.gather(*(dispatch(k, cmd["action"], tid) for k in roles))
            feedback = "，".join(LABEL[r["device"]]+r["text"] for r in replies)
        ok = bool(replies) and all(r["ok"] for r in replies)
        voice = compose(cmd, replies, ok, feedback, body)
        row = dict(task=tid, command=cmd["name"], ok=ok, text=feedback, replies=replies,
                   source="mic" if speech else "click", **voice)
        if speech:
            row.update(raw=speech["text"], match=speech["match"], model=speech["model"], asr_ms=speech["asr_ms"],branch=speech.get("branch","normal"))
        remember(RECENT, tid, (voice["spoken"], voice["style"], voice["live"]))
        log(row)
        return web.json_response(row)


async def collection(req):
    return web.json_response(dict(lines=list(LINES.values()), commands=COMMANDS, **get_collection(DATA, LINES)))


async def sample(req):
    key = req.match_info["key"]
    if key not in LINES:
        raise web.HTTPNotFound()
    if req.method == "GET":
        return web.FileResponse(DATA/"wav"/(key+".wav"))
    buf = await req.read()
    return web.json_response(save_clip(DATA, LINES[key], buf, req.query.get("retake") == "1"))


async def analyze(req):
    return web.json_response(inspect_audio(decode(await req.read()), LINES.get(req.query.get("key"))))


@lru_cache(maxsize=48)
def cached_speech(voice, text, style):
    """仅在内存复用同一模型、同一完整回执与语气的合成，设备状态仍实时读取。"""
    return voice.render(text, style=style)


def render_feedback(voice, text, style, live):
    if not live:
        return cached_speech(voice, text, style)
    if USE_QWEN:
        return voice.render(text, style=style, fresh=True)
    return voice.render(text, style=style)


def audio_response(text, buf, live, ms):
    headers = {"X-Render-Ms": str(ms), "X-Render-Mode": "fresh" if live else "brief"}
    if live and EVIDENCE:
        headers.update(EVIDENCE.headers(text, buf))
    return web.Response(body=buf, content_type="audio/wav", headers=headers)


async def audition(req):
    if not VOICE:
        raise web.HTTPServiceUnavailable(text="本地合成模型未就绪。")
    body = await req.json()
    text, style = body.get("text", ""), body.get("style")
    if not isinstance(text, str) or not 1 <= len(text) <= 36 or style not in ("自然","轻快","提醒"):
        raise web.HTTPBadRequest(text="请输入不超过 36 个字的中文短句。")
    async with SYNTH:
        try:
            live = body.get("live") is True
            start = time.perf_counter()
            buf = await asyncio.to_thread(render_feedback, VOICE, text, style, live)
            ms = round((time.perf_counter()-start)*1000)
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e))
    return audio_response(text, buf, live, ms)


async def export(req):
    if req.path.endswith("clips.csv"):
        items = get_collection(DATA, LINES)
        data = [dict(**line, duration=items["saved"].get(k), notes="、".join(items["issues"].get(k, [])))
                for k, line in LINES.items()]
        return table(dict(key="编号", kind="类别", style="轮次或语气", split="数据集", text="文本",
                          duration="时长秒", notes="复听提示"), data, "clips")
    records = history(DATA/"events.jsonl")
    if req.query.get("mic_since"):
        try:since=float(req.query["mic_since"])
        except ValueError:raise web.HTTPBadRequest()
        records=[r for r in records if r.get("source")=="mic" and r["time"]>=since]
    return export_history(records) if req.path.endswith(".csv") else web.json_response(records)


async def load_model():
    global ENGINE, MODEL, VOICE, SPEAKER, EVIDENCE
    try:
        from speech import Recognizer
        asr_dir = ROOT/os.getenv("VOICE_ASR_MODEL","models/asr")
        tuned = (asr_dir/"config.json").exists()
        filtered=os.getenv("VOICE_FILTERED_MODEL")
        if tuned and filtered and (ROOT/filtered/"frontend.json").is_file():
            from speech import AdaptiveRecognizer
            recognizer=await asyncio.to_thread(AdaptiveRecognizer,asr_dir,ROOT/filtered)
        else:
            recognizer=await asyncio.to_thread(Recognizer,asr_dir if tuned else ROOT/"models/base")
        # Warm up the same decoding path with a training clip. No task or network request.
        if tuned and (DATA/"wav/a00_00.wav").is_file():
            from experiment import read
            warm=read(DATA/"wav/a00_00.wav")
            await asyncio.to_thread(recognizer,warm)
            if hasattr(recognizer,"low"):
                await asyncio.to_thread(recognizer.low,warm)
        ENGINE = recognizer
        MODEL = "Whisper Tiny · 已微调" if tuned else "Whisper Tiny · 未微调"
        if tuned and asr_dir.resolve() == (ROOT/"runs/strong01/best").resolve():
            MODEL += " · 强噪声增强"
        elif tuned and asr_dir.resolve() == (ROOT/"runs/low01/best").resolve():
            MODEL += " · 自适应降噪" if hasattr(recognizer,"low") else " · 低频增强"
    except Exception as err:
        MODEL = "未加载"
        print("ASR:", err, flush=True)
    try:
        if USE_QWEN:
            SPEAKER = "千问加载中"
            def load_qwen():
                from tts.qwen_local import QwenVoice
                return QwenVoice(QWEN_SIZE)
            voice = await asyncio.to_thread(load_qwen)
            if os.getenv("VOICE_STREAM","1")=="1":
                from tts.live_pcm import incremental
                try:
                    warm_text="我在。" if os.getenv("VOICE_NATIVE_FAST")=="1" else "倒计时已经准备好了。"
                    await asyncio.to_thread(incremental,voice,warm_text,"自然",lambda pcm:None)
                except Exception as e:
                    print("流式试音未通过，切换整句合成",repr(e),flush=True)
                    os.environ["VOICE_STREAM"]="0"
                    await asyncio.to_thread(voice.render,"试音",fresh=True)
            else:await asyncio.to_thread(voice.render,"试音",fresh=True)
            try:
                from tts.voice_evidence import VoiceEvidence
                EVIDENCE = await asyncio.to_thread(VoiceEvidence, QWEN_SIZE)
            except Exception as err:
                print("训练记录不可用", repr(err), flush=True)
            VOICE = voice
            SPEAKER = f"Qwen3-TTS {QWEN_SIZE} · LoRA 已微调 · 本人音色"
            return
        from vits_voice import Voice
        voice = await asyncio.to_thread(Voice, ROOT/"models/vits-base", ROOT/os.getenv("VOICE_TTS_MODEL","models/vits-tuned"))
        # 提前初始化卷积算子和拼音词典，试算结果直接丢弃。正式回复仍据实际回执生成。
        await asyncio.to_thread(voice.render, "试音")
        VOICE = voice
        SPEAKER = "VITS · 已微调" if VOICE.tuned else "VITS · 未微调"
        if getattr(VOICE, "metadata", {}).get("objective", "").startswith("speaker_cosine"):
            SPEAKER += " · 声纹微调"
        if getattr(VOICE, "prosody", None):
            SPEAKER += " · 分句停顿"
        if getattr(VOICE, "color", None) is not None:
            SPEAKER += " · 本人音色"
    except Exception as err:
        VOICE = None
        SPEAKER = "系统试播"
        print("TTS:", repr(err), flush=True)


async def synth(req):
    tid = req.match_info["tid"]
    if not VOICE or tid not in RECENT:
        raise web.HTTPNotFound()
    text, style, live = RECENT[tid]
    if live and req.query.get("pcm")=="1" and USE_QWEN and hasattr(VOICE,"api") and os.getenv("VOICE_STREAM","1")=="1":
        from tts.live_pcm import stream
        return await stream(req,VOICE,tid,text,style,SYNTH,log)
    async with SYNTH:
        start = time.perf_counter()
        data = await asyncio.to_thread(render_feedback, VOICE, text, style, live)
        ms = round((time.perf_counter()-start)*1000)
        log(dict(task=tid, tts_ms=ms))
        return audio_response(text, data, live, ms)


async def recognize(req):
    if not ENGINE:
        raise web.HTTPServiceUnavailable(text="识别模型还没就绪，请稍后再试。")
    if RECOGNIZING.locked():
        raise web.HTTPConflict(text="正在识别上一条指令。")
    x = decode(await req.read())
    async with RECOGNIZING:
        start = time.perf_counter()
        value = await asyncio.to_thread(ENGINE.recognize, x)
        idx = next((c["id"] for c in COMMANDS if c["name"] == value["command"]), -1)
        tid = secrets.token_hex(8)
        row = dict(**value, id=idx, asr_ms=round(1000*(time.perf_counter()-start)), model=MODEL, task=tid)
        if req.query.get("practice") == "1":
            return web.json_response(row)
        if idx >= 0:
            remember(HEARD, tid, row)
        else:
            log(dict(row, raw=row["text"], source="mic", command="", ok=False, text="未匹配到指令"))
        return web.json_response(row)


async def start(app):
    app["load"] = asyncio.create_task(load_model())


def on_ready(_message):
    """aiohttp 监听成功后才开浏览器，模型在后台加载，不影响录音。"""
    url = LOCAL + "/" + os.getenv("VOICE_VIEW", "")
    print(f"声台已启动。电脑访问 {url}", flush=True)
    if LAN == "127.0.0.1":
        print("当前仅本机可用。可以录音和预演，真机配对需连接局域网后重启。")
    else:
        print(f"局域网地址 {LAN}。手机和平板请扫主控页上的二维码。")
    print("演示期间请保留此窗口，结束时按 Ctrl+C。", flush=True)
    if not os.getenv("NO_BROWSER"):
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()


async def shutdown(app):
    for ws in list(PEERS.values()):
        await ws.close()


async def timing(req):
    obj = await req.json()
    if obj.get("task") in RECENT:
        log(dict(playback={k: obj.get(k) for k in ("task", "first_ms", "total_ms", "voice", "interrupted")}))
    return web.json_response({})


async def show_sample(req):
    return web.FileResponse(SAMPLE, headers={"Content-Type":"audio/wav"})


async def show_analysis(req):
    return await SHOW.analysis(req, ENGINE)


def create(native=False):
    app = web.Application(middlewares=[protect], client_max_size=600000)
    app.router.add_get("/api/show-sync", SHOW.project)
    app.router.add_get("/api/show-sample", show_sample)
    app.router.add_post("/api/show-analysis", show_analysis)
    app.router.add_get("/api/synth/{tid}", synth)
    app.router.add_post("/api/preview-feedback", preview_feedback)
    app.router.add_post("/api/audition", audition)
    if not native:
        app.router.add_get("/voice-compare", compare)
        app.router.add_get("/qwen-compare", compare)
    for path in (set() if native else PRIVATE) | (PUBLIC- {"/ws"}):
        app.router.add_get(path, static)
    for path, fn in [("/ws", connect), ("/api/info", info), ("/qr/{role:phone|pad}", qr),
                     ("/api/clips", collection), ("/api/history", export),
                     ("/api/events.csv", export), ("/api/clips.csv", export)]:
        app.router.add_get(path, fn)
    for path, fn in [("/api/run", run), ("/api/asr", recognize), ("/api/timing", timing), ("/api/check", analyze)]:
        app.router.add_post(path, fn)
    for method in ("GET", "POST"):
        app.router.add_route(method, "/api/clip/{key}", sample)
    app.on_startup.append(start)
    app.on_shutdown.append(shutdown)
    return app


if __name__ == "__main__":
    if not os.getenv("NO_BROWSER"):
        print("正在检查本机服务…", flush=True)
        try:
            direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with direct.open(LOCAL+"/api/info", timeout=1.5) as response:
                running = json.load(response)
                if running.get("app")=="VoiceStage":
                    if (running.get("qwenSize") or None) != (QWEN_SIZE if USE_QWEN else None):
                        raise SystemExit("当前端口已在运行另一版声台。请在原启动窗口按 Ctrl+C，再打开所需版本。")
                    print("声台正在运行，使用已启动的服务。", flush=True)
                    webbrowser.open(LOCAL+"/"+os.getenv("VOICE_VIEW", ""))
                    raise SystemExit
        except (OSError, ValueError, AttributeError):
            pass
    if os.name == "nt":
        # 本进程仅处理 HTTP/WS 套接字，避免 Windows 断开 WebSocket 时的 Proactor 重置警告。
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    # 切换热点后旧地址可能已失效，避免本机录音也无法打开。
    if LAN != "127.0.0.1":
        try:
            with socket.socket() as check:
                socket.inet_pton(socket.AF_INET, LAN)
                check.bind((LAN, PORT))
        except OSError:
            print(f"局域网地址 {LAN} 暂不可用，改用本机模式。")
            LAN = "127.0.0.1"
    try:
        web.run_app(create(), host=list(set(["127.0.0.1", LAN])), port=PORT, access_log=None, print=on_ready)
    except OSError as exc:
        print(f"启动失败。请检查端口 {PORT} 是否已被占用。{exc}")
        raise SystemExit(1)
