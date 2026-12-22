"""Local-only smoke test. Generate the prompts and read them back without hardware."""
import os,sys,subprocess,time,base64,io,wave
from pathlib import Path
from scipy.signal import resample_poly
import soundfile as sf
import requests
from client import run,KEYS,LABELS
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import start_best
if __name__=="__main__":
    root=Path('runs/kuavo')
    root.mkdir(exist_ok=True,parents=True)
    os.environ.update(VOICE_QWEN_SIZE='1.7B',VOICE_ENGINE='qwen')
    cmd,env=start_best.command(headless=True)
    env['VOICE_PORT']='19768'
    api='http://127.0.0.1:19768/api/'
    s=requests.Session();s.trust_env=False
    def speak(msg):
        r=s.post(api+'audition',json=dict(text=msg,style="自然",live=True),timeout=55)
        r.raise_for_status()
        return r.content
    with (root/'synth.log').open('w') as f:
        p=subprocess.Popen([cmd[0],'-u','desktop_host.py','--serve'],env=env,stdin=subprocess.PIPE,stdout=f,stderr=f)
        try:
            for _ in range(110):
                if p.poll() is not None:raise RuntimeError("check synth.log")
                try:
                    info=s.get(api+'info',timeout=1).json()
                    if info.get("vits"):break
                except requests.RequestException:pass
                time.sleep(1)
            else:raise RuntimeError("service not ready")
            print(info['speaker'],flush=True)
            for label in ("查询机器人状态","查询机器人电量","查询可用手势",*(item[0] for item in LABELS.values())):
                if "--new" in sys.argv and KEYS[label] not in ("salute","praise","victory","highsix","highv"):continue
                if "--salute" in sys.argv and KEYS[label]!="salute":continue
                op=KEYS[label]
                x,sr=sf.read(io.BytesIO(speak(label)))
                buf=io.BytesIO()
                sf.write(buf,resample_poly(x,16000,sr),16000,format='WAV',subtype='PCM_16')
                (root/(op+'.wav')).write_bytes(buf.getvalue())
                r=run(dict(audio=base64.b64encode(buf.getvalue())))
                print(label,r,flush=True)
                t=run(dict(mode="preview",op=op))
                wav=speak(t["spoken"])
                (root/(op+'_reply.wav')).write_bytes(wav)
                print(t["spoken"],len(wav),flush=True)
        finally:
            p.stdin.close()
            p.wait(timeout=50)
