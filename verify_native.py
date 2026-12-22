"""Test-only loopback. No pairing tunnel and no commands sent to the live service."""
import asyncio
import io
import json
import os
import subprocess
import urllib.request
import wave
from pathlib import Path
from aiohttp import web
from playwright.async_api import async_playwright

os.environ.update(VOICE_PORT="18768", VOICE_IP="127.0.0.1")
import app

http = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def inference(route, payload):
    assert route in ("asr?practice=1", "audition")
    with http.open("http://127.0.0.1:8768/api/" + route, data=payload, timeout=20) as resp:
        return resp.read()


class Recognition:
    def recognize(self, x):
        with io.BytesIO() as out:
            with wave.open(out, "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", ""))
                f.writeframes((x*32768).astype("<i2").tobytes())
            row = json.loads(inference("asr?practice=1", out.getvalue()))
        return {key: row[key] for key in ("command", "match", "text")}


class Speech:
    def render(self, text, style, fresh=False):
        assert fresh
        return inference("audition", json.dumps(dict(text=text, style=style, live=True)).encode())


async def main():
    events = []
    app.log = events.append
    app.MODEL = "Whisper Tiny · 已微调 · 隔离联调"
    app.VOICE, app.ENGINE, app.USE_QWEN = Speech(), Recognition(), True
    app.SPEAKER = "Qwen3-TTS · 本机联调"
    server = app.create(native=True)
    server.on_startup.remove(app.start)
    runner = web.AppRunner(server)
    await runner.setup()
    try:
        await web.TCPSite(runner,"127.0.0.1",18768).start()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="msedge", args=["--mute-audio"])
            for key in ("phone","pad"):
                page = await browser.new_page()
                await page.goto(app.link(key))
            for _ in range(50):
                if len(app.PEERS)==2:
                    break
                await asyncio.sleep(.1)
            assert len(app.PEERS)==2
            exe=Path("VoiceStageLocalTest.exe").resolve()
            result=await asyncio.to_thread(subprocess.run,[str(exe),"--self-test"],
                timeout=190, creationflags=subprocess.CREATE_NO_WINDOW)
            assert result.returncode==0,result.returncode
            await browser.close()
        tasks=[r for r in events if "command" in r]
        assert len(tasks)==24 and all(r["ok"] and r["source"]=="mic" and r["live"] for r in tasks)
        assert len({r["command"] for r in tasks})==24
        played=[r["playback"] for r in events if "playback" in r]
        assert len(played)==24,len(played)
        Path("runs/native/loopback.json").write_text(json.dumps(events,ensure_ascii=False,indent=2),encoding="utf8")
        print("WS commands",len(tasks),"max",max(p["first_ms"] for p in played),"ms")
    finally:
        await runner.cleanup()


if __name__=="__main__":
    asyncio.run(main())
