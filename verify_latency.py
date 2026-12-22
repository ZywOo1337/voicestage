"""Offline WAN simulation. Local Edge endpoints use the production pairing bridge.
No public tunnel, robot, external devices or microphone. WPF self-test mutes output.
"""
import asyncio,os,sys,json,subprocess,time,statistics
from pathlib import Path
from aiohttp import ClientSession,web
from playwright.async_api import async_playwright
import public_pair
import start_best
PORT=18768
HOST='http://127.0.0.1:18768'
BRIDGE='http://127.0.0.1:18771'
public_pair.LOCAL=HOST
jitter='--jitter' in sys.argv
ROOT=Path('runs')/('delay_'+sys.argv[1])
ROOT.mkdir(exist_ok=False)
DATA=ROOT/'events.jsonl'

async def check():
    async with ClientSession(trust_env=False) as session:
        for _ in range(175):
            if proc.poll() is not None:raise RuntimeError("model host failed")
            try:
                async with session.get(HOST+'/api/info') as resp:
                    info=await resp.json()
                    if info['online']:raise RuntimeError('occupied')
                    if info.get('vits') and info.get('stream'):break
            except OSError:pass
            await asyncio.sleep(1)
        else:raise RuntimeError('model not ready')
        print(info['speaker'],info['model'],flush=True)
        pair=public_pair.Pair(session)
        pair.public=BRIDGE
        runner=web.AppRunner(pair.apps()[0],access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner,'127.0.0.1',18771).start()
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(channel="msedge",args=["--mute-audio"])
                for role in ('phone','pad'):
                    page=await browser.new_page()
                    # Model propagation on both directions for each action.
                    await page.add_init_script("""(() => {
                      const WS=window.WebSocket, lag=DELAY;
                      let i=location.pathname.endsWith('phone')?0:4;
                      const pattern=[-120,130,220,290,-300,40,-70,340,-190,260,20,190];
                      const latency=()=>JITTER?Math.max(1,lag+pattern[i++%pattern.length]):lag;
                      class TestSocket extends WS {
                        send(data){
                          const d=JSON.parse(data);
                          if (!d.task && !d.sync) return super.send(data);
                          setTimeout(()=>{if(this.readyState===1) super.send(data)},d.sync?lag:latency());
                        }
                        set onmessage(fn){
                          super.onmessage=(evt)=>{
                            const d=JSON.parse(evt.data);
                            if(d.action||d.sync)setTimeout(()=>fn(evt),d.sync?lag:latency());
                            else fn(evt);
                          }
                        }
                      }
                      window.WebSocket=TestSocket;
                    })()""".replace('DELAY',str(int(sys.argv[2])//2)).replace('JITTER',json.dumps(jitter)))
                    await page.goto(pair.url(role))
                for _ in range(100):
                    async with session.get(HOST+'/api/info') as r:info=await r.json()
                    if len(info['online'])==len(info['rtt'])==2:break
                    await asyncio.sleep(.1)
                print('RTT',info['rtt'],flush=True)
                assert len(info['rtt'])==2
                exe=Path('VoiceStageLocalTest.exe').resolve()
                env=dict(os.environ,VOICE_TEST_DIR=str(ROOT.resolve()))
                p=await asyncio.to_thread(subprocess.run,[str(exe),'--self-test'],env=env,timeout=240,creationflags=subprocess.CREATE_NO_WINDOW)
                if p.returncode:raise RuntimeError('WPF test failed')
                await browser.close()
                await asyncio.sleep(.4)
            logs=[json.loads(line) for line in DATA.read_text('utf8').splitlines()]
            tasks=[e for e in logs if 'command' in e]
            since=tasks[1]['time']
            async with session.get(HOST+'/api/history?mic_since='+str(since)) as response:
                recent=await response.json()
                assert len(recent)==len(tasks)-1 and recent[-1]['task']==tasks[1]['task']
            played={e['playback']['task']:e['playback']['first_ms'] for e in logs if 'playback' in e}
            pcm={e['task']:e for e in logs if 'pcm_chunks' in e}
            assert len(tasks)==len(played)==len(pcm)==24 and all(t['ok'] and t['source']=='mic' and t['live'] for t in tasks)
            rows=[]
            for t in tasks:
                k=t['task']
                rows.append(dict(command=t['command'],asr=t['asr_ms'],rtt=max(v['ms'] for v in t['replies']),pcm=pcm[k]['first_pcm_ms'],tts=pcm[k]['tts_ms'],start=played[k]))
            assert not any(e["playback"]["interrupted"] for e in logs if "playback" in e)
            print('estimated voiced onset max',max(played[k]+(pcm[k]['lead_ms'] or 0) for k in played),
                  'min generation buffer',min(pcm[k]['min_buffer_ms'] for k in played if pcm[k]['min_buffer_ms'] is not None),flush=True)
            stats={k:[round(statistics.mean(r[k] for r in rows)),max(r[k] for r in rows)] for k in ('asr','rtt','pcm','tts','start')}
            print(stats,flush=True)
            (ROOT/'summary.json').write_text(json.dumps(dict(simulated_rtt=int(sys.argv[2]),jitter=jitter,model=info['model'],stats=stats,rows=rows),ensure_ascii=False,indent=2),'utf8')
            def benchmark():
                import native_benchmark as b
                b.OUT=ROOT
                b.URL=HOST+'/api/'
                b.emit=lambda **kw:None
                b.main()
            if "--skip-benchmark" not in sys.argv:await asyncio.to_thread(benchmark)
        finally:await runner.cleanup()

if __name__=='__main__':
    os.environ.update(VOICE_QWEN_SIZE='1.7B',VOICE_ENGINE='qwen')
    cmd,env=start_best.command(headless=True)
    env.update(VOICE_PORT=str(PORT),VOICE_TEST_LOG=str(DATA),VOICE_STREAM="1",PYTHONPATH=str(Path.cwd()))
    server="""import asyncio,app,os
from aiohttp import web
from pathlib import Path
from records import history
app.history=lambda _:history(Path(os.environ['VOICE_TEST_LOG']))
app.log=lambda row:app.append(Path(os.environ['VOICE_TEST_LOG']),row)
import desktop_host
asyncio.run(desktop_host.serve())"""
    with (ROOT/'host.log').open('w') as f:
        proc=subprocess.Popen([cmd[0],'-u','-c',server],env=env,stdin=subprocess.PIPE,stdout=f,stderr=f,creationflags=subprocess.CREATE_NO_WINDOW)
        try:asyncio.run(check())
        finally:
            proc.stdin.close()
            proc.wait(timeout=35)
