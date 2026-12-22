"""Prepare fixed Kuavo prompts locally. No recordings, custom text or device requests."""
from pathlib import Path
import hashlib, io, json, os, sys, wave
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from kuavo.agent import ARMS,GESTURES

def phrases():
    yield "我在。"
    yield "请再说一遍指令。"
    yield "没听清，请重新喊夸父。"
    yield "动作没有确认成功，请查看回执，先别重复发送。"
    yield "没有收到可靠的机器人反馈，请检查连接。"
    yield "没有读到可靠的电量。"
    for _,name,words in (*ARMS.values(),*GESTURES.values()):
        for prefix in ("要","要预演"):
            yield prefix+name+"吗？"
        yield words
        yield "预演，"+words
    for t in ["控制器已启动，硬件就绪。","控制器未启动，就绪未确认。","等待站立，就绪未确认。",
              "匹配到的手势有，"+"、".join(x[1] for x in GESTURES.values())+"。"]:
        yield t
        yield "预演，"+t
    yield "预演，左电池百分之78，右电池百分之76。"
    yield "预演，看，这是数字六。"
    yield "预演，耶，拍张照吧！"

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def build():
    voice=None
    folder=ROOT/"runs/qwen17/kuavo-prompts"
    folder.mkdir(exist_ok=True,parents=True)
    files=["runs/qwen17/lora01/"+n for n in ("best.safetensors","voices.safetensors","train.json")]
    files+=["models/qwen17/config.json","models/qwen17/speech_tokenizer/config.json","tts/qwen_local.py","tts/qwen_decode.py","tts/qwen_fast.py"]
    stamps={n:digest(ROOT/n) for n in files}
    weights={n:(ROOT/n).stat().st_mtime_ns//100 for n in ("models/qwen17/model.safetensors","models/qwen17/speech_tokenizer/model.safetensors")}
    manifest=folder/"manifest.json"
    existing=json.loads(manifest.read_text("utf8")) if manifest.is_file() else {}
    saved=existing.get('clips',{}) if existing.get('voice')==stamps and existing.get('weights')==weights else {}
    clips={}
    for i,text in enumerate(dict.fromkeys(phrases())):
        key=saved.get(text)
        if key and Path(key).name==key and (folder/key).is_file() and digest(folder/key)+".wav"==key:
            clips[text]=key
            continue
        if voice is None:
            from tts.qwen_local import QwenVoice
            voice=QwenVoice("1.7B")
        buf=voice.render(text,style="自然",fresh=True)
        key=hashlib.sha256(buf).hexdigest()+".wav"
        path=folder/key
        with wave.open(io.BytesIO(buf)) as f:
            n=f.getnframes()
            if (f.getnchannels(),f.getframerate(),f.getsampwidth())!=(1,24000,2) or not 4800<=n<=240000 or len(f.readframes(n))!=n*2:
                raise ValueError(text)
        voice.cache.save(path,buf)
        if digest(path)!=key[:-4]:raise IOError(path)
        clips[text]=key
        print(i+1,text,len(buf),flush=True)
    tmp=folder/"manifest.tmp"
    tmp.write_text(json.dumps(dict(voice=stamps,weights=weights,clips=clips),ensure_ascii=False,indent=2),"utf8")
    os.replace(tmp,manifest)
    print('ready',len(clips))

if __name__=="__main__":
    os.chdir(ROOT)
    build()
