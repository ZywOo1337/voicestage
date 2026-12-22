"""本机端到端开发自测。输入为明确指定的测试 WAV，输出不进入本人语料和成绩。"""
from pathlib import Path
import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from contextlib import ExitStack

import numpy as np
from playwright.sync_api import sync_playwright
from scipy.signal import resample_poly

from records import decode


def check(path, repeat=1):
    audio = decode(path.read_bytes())
    with ExitStack() as stack:
        data = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        with wave.open(str(data/"simulated.wav"), "wb") as out:
            out.setparams((1,2,48000,0,"NONE",""))
            x = resample_poly(np.pad(audio, (9600, 64000)), 3, 1)
            out.writeframes((np.clip(x, -1, 1)*32767).astype("<i2").tobytes())
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = str(sock.getsockname()[1])
        root = "http://127.0.0.1:"+port
        proc = subprocess.Popen([sys.executable,"app.py"], env=dict(os.environ,
            VOICE_IP="127.0.0.1",VOICE_PORT=port,NO_BROWSER="1",VOICE_DATA=str(data)))
        stack.callback(proc.wait)
        stack.callback(proc.kill)
        for _ in range(50):
            try:
                urls = json.load(urllib.request.urlopen(root+"/api/info",timeout=3))["urls"]
                break
            except OSError:
                time.sleep(.3)
        else:
            raise RuntimeError("无法启动主控")
        p = stack.enter_context(sync_playwright())
        b = p.chromium.launch(channel="msedge",args=["--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream","--use-file-for-fake-audio-capture="+str(data/"simulated.wav")])
        stack.callback(b.close)
        for url in urls.values():
            remote = b.new_page()
            remote.goto(url)
            remote.wait_for_function("document.querySelector('#network').textContent.includes('已连接')")
        desk = b.new_page()
        desk.goto(root)
        desk.wait_for_function("modelReady&&vits",timeout=90000)
        for i in range(repeat):
            desk.click("#mic")
            desk.wait_for_selector(".live")
            desk.wait_for_timeout(round(len(audio)/16)+950)
            desk.click("#mic")
            desk.wait_for_function("n=>!busy && logEntries.length>n",arg=i)
            desk.wait_for_function("logEntries[0].total_ms>0 || !logEntries[0].ok",timeout=20000)
            row = desk.evaluate("logEntries[0]")
            print("DEV:",row,flush=True)
            assert row["source"]=="mic" and row["ok"] and row["total_ms"]>0 and row["tts_ms"]>0


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("wav",type=Path,help="单声道 16 kHz PCM16 WAV，时长不超过 13 秒")
    cli.add_argument("--repeat",type=int,default=1)
    args=cli.parse_args()
    check(args.wav,args.repeat)
