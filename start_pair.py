"""已有服务直接打开。只在本机端口空闲时启动新版主控和配对服务。"""
import asyncio
import os
import json
import sys
import time
import subprocess
import webbrowser
import urllib.request
from pathlib import Path
from public_pair import DASH,LOCAL,run
from start_best import PORT,command

direct=urllib.request.build_opener(urllib.request.ProxyHandler({}))

def get(url):
    try:
        with direct.open(url,timeout=2) as res:
            return json.load(res)
    except (OSError,ValueError):
        return {}

if __name__=='__main__':
    if 'ready' in get(DASH+'/status'):
        webbrowser.open(DASH)
        sys.exit()
    if get(LOCAL+'/api/info').get('app')!='VoiceStage':
        cmd,env=command(headless=True)
        proc=subprocess.Popen(cmd,env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(15):
            if get(LOCAL+'/api/info').get('app')=='VoiceStage':break
            if proc.poll() is not None:raise SystemExit(f'主控启动失败，请检查 {PORT} 端口。')
            time.sleep(1)
    print('正在建立临时公网连接。请保持此窗口开启，结束时在配对页面点击关闭公网连接。',flush=True)
    try:asyncio.run(run())
    except KeyboardInterrupt:pass
