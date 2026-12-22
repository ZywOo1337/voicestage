"""Independent Edge sessions, a fake microphone and a disposable data directory."""
import os, subprocess, sys, tempfile, time, urllib.request, json
from pathlib import Path
from playwright.sync_api import sync_playwright
from contextlib import ExitStack
from catalog import COMMANDS

def check():
    with ExitStack() as stack:
        data=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        root="http://127.0.0.1:18675"
        proc=subprocess.Popen([sys.executable,"app.py"],env=dict(os.environ,VOICE_DATA=str(data),VOICE_PORT='18675',VOICE_IP='127.0.0.1',NO_BROWSER="1"))
        stack.callback(proc.wait)
        stack.callback(proc.kill)
        def info():return json.load(urllib.request.urlopen(root+"/api/info",timeout=3))
        for _ in range(60):
            try: state=info();break
            except OSError: time.sleep(.5)
        else:raise RuntimeError("Server unavailable")
        p=stack.enter_context(sync_playwright())
        import numpy as np, wave
        with wave.open(str(data/'source.wav'),'wb') as f:
            f.setparams((1,2,48000,0,"NONE",""))
            f.writeframes((5000*np.sin(np.arange(96000)*.055)).astype('<i2').tobytes())
        b=p.chromium.launch(channel="msedge",args=["--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream","--use-file-for-fake-audio-capture="+str(data/'source.wav')])
        stack.callback(b.close)
        errors=[]
        def page(url,w,h):
            x=b.new_page(viewport={"width":w,"height":h})
            x.on("pageerror",lambda e:errors.append(str(e)))
            x.goto(url)
            return x
        desk=page(root,1380,920)
        desk.wait_for_selector('#homeTab.active')
        desk.click('#stageTab')
        desk.locator("#speak").uncheck()
        desk.locator('.group button').first.wait_for()
        assert desk.locator('.group button').count()==24
        desk.click('#practice')
        desk.wait_for_function("Array.from(document.querySelectorAll('.screens iframe')).filter(f=>f.contentWindow.previewCommand).length===2")
        desk.locator('#simQuick button').first.click()
        assert desk.frame_locator('.pad iframe').locator('#value').inner_text()=='声音的旅程'
        assert desk.frame_locator('.phone iframe').locator('#badge').inner_text()=='倒计时中'
        desk.locator('#simQuick button').nth(2).click()
        assert desk.frame_locator('.pad iframe').locator('#value').inner_text()=='频谱分析'
        assert not info()['online'] and not (data/'events.jsonl').exists()
        desk.click('#practice')
        desk.context.set_offline(True)
        desk.wait_for_selector('#offline',timeout=8000)
        desk.context.set_offline(False)
        desk.click('#retry')
        desk.wait_for_selector('#offline',state='hidden')
        print('PASS: isolated rehearsal, disconnect and recovery',flush=True)
        desk.locator('.group button').nth(20).click()
        desk.wait_for_function("document.querySelector('#feedback').innerText.includes('未连接')")
        pad=page(state["urls"]["pad"],1024,768)
        phone=page(state["urls"]["phone"],390,844)
        for x in [pad,phone]:x.wait_for_function("document.querySelector('#network').innerText.includes('已连接')")
        for i in [0,1,2,3,4,5,6,7,8,9,15,16,17,10,11,12,13,14,18,19,20,21,22,23]:
            desk.locator('.group button').nth(i).click()
            desk.wait_for_function("!busy")
            r=json.loads((data/'events.jsonl').read_text(encoding='utf8').splitlines()[-1])
            assert r['ok'] and r['command']==COMMANDS[i]['name'],r
            if i==20:
                assert pad.locator('#value').inner_text()=='声音的旅程'
                assert phone.locator('#badge').inner_text()=='倒计时中'
                desk.screenshot(path=str(Path(tempfile.gettempdir())/'voicecheck.png'))
        desk.click('#studioTab')
        desk.click('#readiness')
        assert desk.locator('#progressBody button').count()==6
        desk.click('#progressDialog .close')
        desk.click('#pilot')
        assert desk.locator('#list small').all_text_contents()==['001','021','041','241','247','253']
        desk.click('#leavePilot')
        desk.click('#asr')
        desk.click('#settings')
        desk.wait_for_selector('#config[open]')
        desk.click('#config .close')
        desk.screenshot(path=str(Path(tempfile.gettempdir())/'voiceStudio.png'))
        desk.click('#testMic')
        desk.wait_for_selector('.live')
        desk.wait_for_timeout(800)
        desk.click('#rec')
        desk.wait_for_function("!busy")
        assert desk.locator('#save').is_disabled()
        desk.click('#cancel')
        desk.click('#rec')
        desk.wait_for_selector('.live')
        desk.wait_for_timeout(1300)
        desk.click('#rec')
        desk.wait_for_function("!busy")
        desk.reload()
        desk.wait_for_function("document.querySelector('#inputState').textContent.includes('草稿')")
        desk.click('#save')
        desk.wait_for_timeout(400)
        desk.wait_for_function("document.querySelectorAll('#list .done').length===1",timeout=5000)
        desk.reload()
        desk.click('#studioTab')
        desk.wait_for_selector('#list .done')
        assert len(list((data/'wav').glob('*.wav')))==1
        desk.locator('#list .done').first.click()
        desk.click('#rec')
        desk.wait_for_selector('.live')
        desk.wait_for_timeout(1000)
        desk.click('#rec')
        desk.click('#save')
        desk.wait_for_function("!busy")
        assert len(list((data/'retakes').glob('*.wav')))==1
        assert not errors,errors
        print('PASS: offline, 24 commands, two screens, recording + resume',flush=True)
        for _ in range(100):
            state=info()
            if state['model'] not in ('正在加载','未加载'):break
            desk.wait_for_timeout(400)
        print('Model:',state['model'],flush=True)
        if state['model']=='未加载':raise RuntimeError("ASR not loaded")
        desk.click('#stageTab')
        desk.wait_for_function("modelReady && vits",timeout=60000)
        desk.click('#settings')
        desk.select_option('#style',label='提醒')
        desk.click('#audition')
        desk.wait_for_selector('#demo',timeout=20000)
        desk.click('#config .close')
        desk.click('#mic')
        desk.wait_for_selector('.live')
        desk.wait_for_timeout(1200)
        desk.click('#mic')
        desk.wait_for_function("!busy")
        assert 'asr_ms' in (data/'events.jsonl').read_text(encoding="utf8")
        print('PASS: microphone to recognizer (synthetic signal only)')
        desk.locator('#speak').check()
        desk.locator('.group button').first.click()
        desk.wait_for_function("logEntries[0]?.total_ms > 0",timeout=15000)
        final=desk.evaluate("logEntries[0]")
        assert final['tts_ms']>0 and 'VITS' in final['voice'],final
        print('PASS: VITS feedback', final, flush=True)
        desk.click('#recordsTab')
        assert desk.locator('#history tbody tr').count()==10
        assert '平板' in urllib.request.urlopen(root+'/api/events.csv').read().decode('utf-8-sig')
        desk.click('#studioTab')
        desk.click('#tts')
        desk.fill('#number','241')
        desk.press('#number','Enter')
        assert desk.inner_text('#split')=='验证集'
        desk.screenshot(path=str(Path(tempfile.gettempdir())/'voiceTTS.png'))
        desk.keyboard.press('Space')
        desk.wait_for_selector('.live')
        desk.wait_for_timeout(3000)
        desk.keyboard.press('Space')
        desk.wait_for_function("!busy && !document.querySelector('#save').disabled")
        desk.keyboard.press('Enter')
        desk.wait_for_function("!busy")
        assert len(list((data/'wav').glob('t*.wav')))==1
        desk.click('#pilot')
        for index in [1,21,41,247,253]:
            assert str(index).zfill(3) in desk.inner_text('#tag')
            desk.click('#rec')
            desk.wait_for_selector('#rec.live')
            desk.wait_for_timeout(2900)
            desk.click('#rec')
            desk.wait_for_function("!busy && !document.querySelector('#save').disabled")
            desk.click('#save')
            desk.wait_for_function('!busy')
            if index==21:
                desk.reload()
                desk.wait_for_selector('#pilotInfo')
        assert len(list((data/'wav').glob('t*.wav')))==6
        assert '试录已完成' in desk.inner_text('#pilotText')
        print('PASS: six-sentence pilot with existing samples and reload',flush=True)
        desk.click('#asr')
        desk.check('#continuous')
        desk.keyboard.press('Space')
        desk.wait_for_selector('#rec.live')
        desk.wait_for_timeout(800)
        desk.keyboard.press('Space')
        desk.wait_for_function("!busy && !document.querySelector('#save').disabled")
        desk.keyboard.press('Enter')
        desk.wait_for_selector('#rec.live',timeout=5000)
        desk.wait_for_timeout(700)
        desk.keyboard.press('Space')
        desk.wait_for_function("!busy")
        desk.keyboard.press("Escape")
        assert not desk.is_checked('#continuous')
        print('PASS: audition, CSV, TTS recording, keyboard and continuous recording',flush=True)
        assert not errors, errors
if __name__=='__main__':check()
