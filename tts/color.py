"""将个人 VITS 合成的语音转换为本人的参考音色。只在本地使用已授权的录音。"""
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
import torch
from scipy.signal import resample_poly
from safetensors.torch import load_file, save_file
from vits_data import STYLES
from tts.prosody import read_wav

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT/'models/converter'


class Color:
    def __init__(self,device='cpu',folder=None):
        path = ENGINE/'checkpoint.pth'
        if hashlib.sha256(path.read_bytes()).hexdigest() != '9652c27e92b6b2a91632590ac9962ef7ae2b712e5c5b7f4c34ec55ee2b37ab9e':
            raise ValueError('音色转换权重校验失败')
        sys.path.append(str(ENGINE))
        try:
            from openvoice.models import SynthesizerTrn
        finally:
            sys.path.pop()
        self.device = device
        self.window = torch.hann_window(1024,device=device)
        cfg = json.loads((ENGINE/'config.json').read_text())['model']
        self.model = SynthesizerTrn(0,513,n_speakers=0,**cfg)
        state = torch.load(path,map_location='cpu',weights_only=True)['model']
        self.model.load_state_dict(state)
        self.model.requires_grad_(False).to(device).eval()
        if folder:
            self.targets = load_file(str(folder/'references.safetensors'),device=str(device))
            self.config = json.loads((folder/'color.json').read_text(encoding='utf8'))
            for style in STYLES:
                v = self.targets[style]
                if v.shape!=(1,256,1) or not torch.isfinite(v).all():
                    raise ValueError('参考音色无效')

    def spec(self,x):
        y = torch.from_numpy(resample_poly(x,441,320).copy()).to(self.device)[None]
        y = torch.nn.functional.pad(y,(384,384),mode='reflect')
        f = torch.stft(y,1024,256,window=self.window,center=False,return_complex=True)
        return (f.abs().square()+1e-6).sqrt()

    def embed(self,spec):
        return self.model.ref_enc(spec.transpose(1,2)).unsqueeze(-1)

    @torch.inference_mode()
    def convert(self,x,style):
        cfg = self.config[style]
        spec = self.spec(x)
        source = self.embed(spec)
        target = self.targets[style]
        shift = torch.lerp(source,target,cfg['strength'])
        lengths = torch.tensor([spec.size(-1)],device=self.device)
        out = self.model.voice_conversion(spec,lengths,source,shift,tau=cfg['tau'])[0][0,0]
        y = resample_poly(out.cpu().numpy(),320,441).copy()
        peak = np.max(np.abs(y))
        if not np.isfinite(y).all() or peak < .005:
            raise ValueError('音色转换波形异常')
        y *= min(.93/peak,np.linalg.norm(x)/np.linalg.norm(y))
        if cfg.get('crossover'):
            from tts.clarity import blend
            y = blend(x,(y*32767).astype('<i2').astype('float32')/32768,cfg['crossover'])
        return y


@torch.inference_mode()
def references(data,folder):
    torch.set_num_threads(4)
    color = Color()
    rows = [json.loads(line) for line in (data/'train.jsonl').read_text(encoding='utf8').splitlines()]
    if not all(r['kind']=='tts' and r['split']=='train' for r in rows):
        raise ValueError('训练清单错误')
    targets = {}
    for style in STYLES:
        clips = [r for r in rows if r['style']==style]
        values = torch.cat([color.embed(color.spec(read_wav(data/'wav'/(r['key']+'.wav')))) for r in clips])
        targets[style] = values.mean(0,keepdim=True)
        print(style,len(clips),values.shape,flush=True)
    folder.mkdir(exist_ok=False,parents=True)
    save_file(targets,str(folder/'references.safetensors'))
    (folder/'color.json').write_text(json.dumps({s:dict(strength=1.,tau=.3) for s in STYLES},ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    references(Path('runs/voice01'),Path('runs/voice04/ref'))
