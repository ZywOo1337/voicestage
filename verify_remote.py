"""Edge 移动端布局、交互、刷新和回执检查。只用临时目录与回环地址，不载入模型。"""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
from contextlib import ExitStack
from pathlib import Path
from playwright.sync_api import sync_playwright

def check():
    with ExitStack() as stack:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=str(sock.getsockname()[1])
        data=stack.enter_context(tempfile.TemporaryDirectory())
        root="http://127.0.0.1:"+port
        env=dict(os.environ,VOICE_DATA=data,VOICE_IP="127.0.0.1",VOICE_PORT=port,NO_BROWSER="1")
        cmd="import app; a=app.create(); a.on_startup.remove(app.start); app.web.run_app(a,host='127.0.0.1',port=app.PORT,access_log=None)"
        if os.name == 'nt':
            cmd="import asyncio; asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy()); "+cmd
        proc=subprocess.Popen([sys.executable,"-c",cmd],env=env,cwd=Path(__file__).parent)
        stack.callback(proc.wait)
        stack.callback(proc.kill)
        def request(endpoint="info", body=None):
            payload=None if body is None else json.dumps(body).encode()
            return json.load(urllib.request.urlopen(root+"/api/"+endpoint,data=payload,timeout=4))
        for _ in range(60):
            try:
                urls=request()["urls"]
                break
            except OSError: time.sleep(.2)
        else:raise RuntimeError("临时服务未响应")
        p=stack.enter_context(sync_playwright())
        b=p.chromium.launch(channel="msedge")
        stack.callback(b.close)
        errors=[]
        def online(page):
            page.wait_for_function("document.querySelector('#network').textContent.includes('已连接')",timeout=8000)
        def join(role,w,h):
            x=b.new_page(viewport={"width":w,"height":h},has_touch=True,is_mobile=True)
            x.on("pageerror",lambda e:errors.append(str(e)))
            x.goto(urls[role]); online(x)
            return x
        pad=join("pad",1024,768)
        phone=join("phone",390,844)
        def screenshot(x,name):
            if os.environ.get("REMOTE_CHECK"):
                x.screenshot(path=str(Path(os.environ["REMOTE_CHECK"])/(name+".png")),full_page=True)
            dims=x.evaluate("[innerWidth,innerHeight,document.documentElement.scrollWidth,document.documentElement.scrollHeight]")
            assert dims[2]<=dims[0] and dims[3]<=dims[1]+1,(name,"overflow",dims)
        def send(i):
            row=request("run",dict(id=i))
            assert row["ok"],(i,row)
            return row
        for n in [0,1,2,3,4,5,6,7,8,9,15,16,17,10,11,12,13,14,18,19,20,21,22,23]:
            r=send(n)
            if n==20:
                assert pad.inner_text("#value")=="声音的旅程"
                assert phone.inner_text("#badge")=="倒计时中"
                screenshot(pad,"intro")
                screenshot(phone,"running")
        assert "未打开" in request()["states"]["pad"]
        pad.tap("button[data-action='open']")
        pad.tap("button[data-page='1']")
        assert pad.inner_text("#value")=="时域波形"
        screenshot(pad,"wave")
        pad.locator("#pitch").focus()
        pad.keyboard.press("ArrowRight")
        assert "500" in pad.inner_text("#readout")
        pad.tap("#tone")
        pad.tap("button[data-action='spectrum']")
        assert "500" in pad.inner_text("#result")
        assert "第3页" in send(5)["text"]
        screenshot(pad,"spectrum")
        pad.set_viewport_size({"width":768,"height":1024})
        pad.reload()
        online(pad)
        assert "500" in pad.inner_text("#result")
        screenshot(pad,"spectrum-portrait")
        pad.set_viewport_size({"width":1024,"height":640})
        screenshot(pad,"spectrum-short")
        pad.set_viewport_size({"width":768,"height":1024})
        for n in [3,4,5]:
            pad.tap("button[data-page='%d']"%n)
            pad.tap("button[data-option='1']")
            assert pad.inner_text("#explain")
            screenshot(pad,"slide%d"%n)
        assert not request("run",dict(id=1))["ok"]
        pad.reload();online(pad)
        assert '答对了' in pad.inner_text('#explain')
        pad.keyboard.press('ArrowLeft')
        assert '第5页' in send(5)['text']
        pad.keyboard.press('ArrowRight')
        phone.tap("[data-action='one']")
        phone.tap("#toggle")
        phone.wait_for_function("document.querySelector('#value').textContent==='00:59'",timeout=3000)
        phone.reload()
        online(phone)
        phone.tap("#toggle")
        assert phone.inner_text("#badge")=="已暂停"
        assert "秒" in send(14)["text"]
        phone.set_viewport_size({"width":844,"height":390})
        screenshot(phone,"wide")
        phone.set_viewport_size({"width":320,"height":568})
        screenshot(phone,"small")
        assert "暂停" in request()["states"]["phone"]
        # 模拟网络层到达延迟，过期任务不应改变当前页。
        pad.evaluate("socket.onmessage({data:JSON.stringify({task:'late',action:'first',expires:Date.now()-5000})})")
        assert "第6页" in send(5)["text"]
        pad.evaluate("socket.close()")
        pad.wait_for_function("document.querySelector('#network').textContent.includes('重连')")
        online(pad)
        send(20)
        for x in (pad,phone): x.evaluate("disconnect()")
        phone.wait_for_timeout(200)
        assert not errors,errors
        print("PASS: remote commands, classroom, timer, reload, timeout and reconnect")
if __name__=="__main__":
    check()
