"""只为程序预定义的固定回执保存合成缓存，输入框自定义文本不写入磁盘。"""
import hashlib
import io
import os
import tempfile
import wave
from pathlib import Path
from tts.qwen_warm import SAMPLES

ROOT=Path(__file__).resolve().parents[1]


class ReplyCache:
    def __init__(self,folder):
        version=hashlib.sha256(b'Qwen3-TTS-12Hz:pcm24:v1')
        for path in [folder/'best.safetensors',folder/'voices.safetensors',folder/'train.json',
                     ROOT/'tts/qwen_local.py',ROOT/'tts/qwen_fast.py',ROOT/'tts/qwen_decode.py']:
            version.update(path.read_bytes())
        self.directory=folder.resolve().parent/'replies'/version.hexdigest()[:20]

    def path(self,text,style):
        if text not in SAMPLES.get(style,()):
            return None
        key=hashlib.sha256((style+'\n'+text).encode()).hexdigest()
        return self.directory/(key+'.wav')

    def read(self,path):
        if path is None:
            return None
        try:
            if path.stat().st_size>250000:
                return None
            buf=path.read_bytes()
            with wave.open(io.BytesIO(buf)) as f:
                n=f.getnframes()
                if ((f.getnchannels(),f.getframerate(),f.getsampwidth())==(1,24000,2)
                    and 4800<=n<=120000 and len(f.readframes(n))==n*2):
                    return buf
        except (OSError,EOFError,wave.Error):
            pass
        return None

    def save(self,path,buf):
        if path is None:
            return
        self.directory.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.directory,delete=False) as f:
            temp=Path(f.name)
            f.write(buf)
        try:
            os.replace(temp,path)
        finally:
            temp.unlink(missing_ok=True)
