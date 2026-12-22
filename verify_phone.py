"""用临时双声道 AAC 文件验证分句、校对、拒绝错位与不覆盖。"""
from pathlib import Path
from contextlib import ExitStack
import json, os, socket, sys, subprocess, tempfile, time, urllib.request, urllib.error
import av
import numpy as np
from playwright.sync_api import sync_playwright
from phone import PARTS, read_audio, intervals


def fixture(path):
    # 多读了一个短句。用带起伏的测试音代替麦克风，不放进正式语料。
    with av.open(str(path),"w",format="mp4") as output:
        stream=output.add_stream("aac",rate=44100)
        stream.layout="stereo"
        for i in range(7):
            t=np.arange(int(44100*(4+i*.1)))/44100
            signal=.2*np.sin((260+i*35)*2*np.pi*t)*(.55+.4*np.cos(12*t))
            x=np.pad(signal,(44100,44100)).astype("float32")
            frame=av.AudioFrame.from_ndarray(np.vstack([x,x]),format="fltp",layout="stereo")
            frame.sample_rate=44100
            for pkt in stream.encode(frame):
                output.mux(pkt)
        for pkt in stream.encode():
            output.mux(pkt)


def check():
    with ExitStack() as stack:
        temp=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        path=temp/"00试录.m4a"
        fixture(path)
        assert len(intervals(read_audio(path.read_bytes()),1.15))==7
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=str(sock.getsockname()[1])
        url="http://127.0.0.1:"+port
        proc=subprocess.Popen([sys.executable,"-u","phone.py"],env=dict(os.environ,VOICE_DATA=str(temp),
                              VOICE_IP="127.0.0.1",PROMPT_PORT=port,NO_BROWSER="1"))
        stack.callback(proc.wait)
        stack.callback(proc.kill)
        for _ in range(50):
            try:
                urllib.request.urlopen(url,timeout=1).close()
                break
            except OSError:time.sleep(.25)
        p=stack.enter_context(sync_playwright())
        b=p.chromium.launch(channel="msedge")
        stack.callback(b.close)
        d=b.new_page(viewport={"width":1024,"height":768})
        errors=[]
        d.on("pageerror",lambda exc:errors.append(str(exc)))
        d.set_default_timeout(7000)
        d.goto(url)
        assert d.locator("#lines button").count()==6
        assert d.locator("#group option").count()==19
        d.click("#next")
        assert d.locator("#lines button").count()==24
        d.goto(url+"/import")
        d.on("response",lambda r: print(r.status,r.url,flush=True) if r.status>=400 else None)
        d.wait_for_function("document.querySelector('#part').options.length===19")
        d.set_input_files("#file",str(path))
        d.click("#process")
        d.wait_for_timeout(700)
        print(errors,d.inner_text('#message'),flush=True)
        d.wait_for_selector(".seg")
        assert d.locator(".seg").count()==7 and d.is_disabled("#save")
        d.locator(".seg button").first.click()
        d.wait_for_function("document.querySelector('audio').currentTime>1")
        d.locator(".seg").nth(1).get_by_text("剔除").click()
        d.click("#undo")
        assert d.locator(".seg").count()==7
        d.locator(".seg").nth(1).get_by_text("剔除").click()
        d.check("#reviewed")
        d.click("#save")
        d.wait_for_function("document.querySelector('#status').textContent.includes('已保存 6 句')")
        assert len(list((temp/"wav").glob("*.wav")))==6
        items=[json.loads(line) for line in (temp/"clips.jsonl").read_text(encoding="utf8").splitlines()]
        assert [i["key"] for i in items]==[r["key"] for r in PARTS[0]["lines"]]
        d.click("#process")
        d.wait_for_selector(".seg")
        d.locator(".seg").nth(0).get_by_text("剔除").click()
        d.check("#reviewed")
        d.click("#save")
        d.wait_for_function("document.querySelector('#status').textContent.includes('跳过 6 句')")
        assert len((temp/"clips.jsonl").read_text(encoding="utf8").splitlines())==6
        assert not errors,errors
        print("PASS: 19 groups, 44.1 kHz stereo M4A, 7 cuts, edit, undo, preview, 6 saved, duplicate skipped")


if __name__=="__main__":check()
