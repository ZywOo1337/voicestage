"""在独立端口启动新版声台，既有演示不受影响。"""
import os
from pathlib import Path
import subprocess
import sys

PORT = 8768
ROOT = Path(__file__).resolve().parent
ASR = 'runs/low01/best'
FILTERED = 'runs/low02/best'
TTS = 'runs/voice04/best'


def command(headless=False):
    env = dict(os.environ, VOICE_PORT=str(PORT), VOICE_IP='127.0.0.1',VOICE_VIEW=os.getenv('VOICE_VIEW','#voice'),
               VOICE_ASR_MODEL=ASR,VOICE_FILTERED_MODEL=FILTERED,VOICE_TTS_MODEL=TTS, HF_HUB_OFFLINE='1',
               PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1')
    if headless:
        env['NO_BROWSER'] = '1'
    qwen = os.environ.get('VOICE_CPU')!='1' and os.environ.get('VOICE_ENGINE','qwen')=='qwen'
    size = env.get('VOICE_QWEN_SIZE','0.6B')
    if qwen and size not in ('0.6B','1.7B'):
        raise SystemExit('千问规格可选 0.6B 或 1.7B')
    name = 'qwen17' if size=='1.7B' else 'qwen'
    files = [f'models/{name}/model.safetensors', f'models/{name}/speech_tokenizer/model.safetensors',
             f'runs/{name}/lora01/best.safetensors', f'runs/{name}/lora01/voices.safetensors',
             f'runs/{name}/lora01/train.json'] if qwen else [
             TTS+'/adapter.safetensors', TTS+'/color.json', TTS+'/prosody.json',
             TTS+'/references.safetensors', 'models/converter/checkpoint.pth']
    for name in [ASR+'/model.safetensors', *files]:
        if not (ROOT/name).is_file():
            raise SystemExit(f'缺少文件 {name}')
    env['VOICE_ENGINE']='qwen' if qwen else 'vits'
    if headless and qwen:
        env.update(USE_TF='0',USE_FLAX='0',OMP_NUM_THREADS='3',MKL_NUM_THREADS='3',
                   VOICE_NATIVE_FAST='1')
        # Reuse compiled Python modules between desktop launches.
        if 'PYTHONDONTWRITEBYTECODE' not in os.environ:
            env.pop('PYTHONDONTWRITEBYTECODE',None)
    gpu = ROOT/('.venv-qwen' if qwen else '.venv-gpu')
    package = gpu/'Lib/site-packages'
    exe = Path(sys.executable)
    if (gpu/'Scripts/python.exe').is_file() and all((package/m).exists() for m in ('sherpa_onnx','qrcode','rapidfuzz')):
        home = next(Path(s.split('=',1)[1].strip()) for s in (gpu/'pyvenv.cfg').read_text().splitlines() if s.startswith('home ='))
        if home.exists() and os.environ.get('VOICE_CPU')!='1':
            exe = gpu/'Scripts/python.exe'
            env['PATH'] = os.pathsep.join([str(home),str(home/'Library/bin'),str(home/'Scripts'),env['PATH']])
    if qwen and exe != gpu/'Scripts/python.exe':
        raise SystemExit('无法找到千问 GPU 运行环境，请检查 .venv-qwen')
    return [str(exe),'-u','app.py'],env


if __name__=='__main__':
    cmd,env = command()
    sys.exit(subprocess.call(cmd,env=env,cwd=ROOT))
