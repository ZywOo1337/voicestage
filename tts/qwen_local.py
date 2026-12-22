"""本机 Qwen3-TTS，冻结主干，用可合并 LoRA 调整末层注意力。"""
import json
import math
import threading
from pathlib import Path
import numpy as np
import torch
from torch import nn
from safetensors.torch import load_file
from qwen_tts import Qwen3TTSModel, VoiceClonePromptItem

ROOT = Path('runs/qwen')
BASE = Path('models/qwen')
STYLES = ('自然','轻快','提醒')


def model_dirs(size):
    if size=='0.6B':
        return BASE,ROOT
    if size=='1.7B':
        return Path('models/qwen17'),Path('runs/qwen17')
    raise ValueError(f'未知的千问模型规格 {size}')


def load_base(size='0.6B'):
    torch.set_num_threads(3)
    if not torch.cuda.is_available():
        raise RuntimeError('需要 CUDA')
    api = Qwen3TTSModel.from_pretrained(str(model_dirs(size)[0]),device_map='cuda:0',
            dtype=torch.bfloat16,attn_implementation='sdpa',local_files_only=True)
    api.model.eval().requires_grad_(False)
    return api


class LoRA(nn.Module):
    def __init__(self,layer,rank,scale):
        super().__init__()
        self.layer = layer
        self.scale = scale
        self.a = nn.Parameter(torch.empty(rank,layer.in_features,device=layer.weight.device))
        self.b = nn.Parameter(torch.zeros(layer.out_features,rank,device=layer.weight.device))
        nn.init.kaiming_uniform_(self.a,a=math.sqrt(5))

    def forward(self,x):
        delta = (x.float() @ self.a.T @ self.b.T) * self.scale
        return self.layer(x) + delta.to(x.dtype)


def adapt(talker, cfg):
    for layer in talker.model.layers[-cfg['layers']:]:
        for key in cfg['projections']:
            old = getattr(layer.self_attn,key)
            setattr(layer.self_attn,key,LoRA(old,cfg['rank'],cfg['alpha']/cfg['rank']))


def adapter(talker):
    return {k:v for k,v in talker.named_parameters() if v.requires_grad}


@torch.no_grad()
def restore(api,folder):
    cfg=json.loads((folder/'train.json').read_text(encoding='utf8'))
    t=api.model.talker
    adapt(t,cfg)
    weights=load_file(str(folder/'best.safetensors'))
    params=adapter(t)
    assert weights.keys()==params.keys()
    for k,v in params.items():
        v.copy_(weights[k])
    for layer in t.model.layers[-cfg['layers']:]:
        for key in cfg['projections']:
            w=getattr(layer.self_attn,key)
            w.layer.weight.add_((w.b@w.a*w.scale).to(w.layer.weight.dtype))
            setattr(layer.self_attn,key,w.layer)
    return load_file(str(folder/'voices.safetensors'),device='cuda:0')


@torch.inference_mode()
def synthesize(api,voices,text,style):
    prompt=VoiceClonePromptItem(ref_code=None,ref_spk_embedding=voices[style],
                                x_vector_only_mode=True,icl_mode=False)
    waves,sr=api.generate_voice_clone(text=text,language='Chinese',voice_clone_prompt=[prompt],
        non_streaming_mode=True, max_new_tokens=min(400,32+len(text)*8),
        temperature=.75,top_k=30,subtalker_temperature=.8)
    x=np.asarray(waves[0],dtype=np.float32).ravel()
    if len(x)>=(min(400,32+len(text)*8)-2)*1920:
        raise ValueError('合成达到长度限制，已取消播放。请缩短文本。')
    if not np.isfinite(x).all() or np.max(np.abs(x))<.005 or sr!=24000:
        raise ValueError('千问输出波形无效')
    return x * min(1.,.94/np.max(abs(x)))

class QwenVoice:
    """供声台试听和播报共用，保留原生 24 kHz 输出。"""
    tuned=True
    def __init__(self,size='0.6B'):
        import os
        self.lock=threading.Lock()
        from tts.qwen_cache import ReplyCache
        folder=model_dirs(size)[1]/'lora01'
        self.cache=ReplyCache(folder)
        self.api=load_base(size)
        self.voices=restore(self.api,folder)
        self.fast=False
        if os.getenv('QWEN_GRAPH','1')=='1':
            from tts.qwen_fast import enable
            try:
                enable(self.api)
                self.fast=True
                print('Qwen CUDA graph enabled',flush=True)
            except Exception as e:
                print('Qwen CUDA graph unavailable',repr(e),flush=True)

        self.stats={}
        if self.fast and os.getenv('QWEN_DECODE','1')=='1':
            try:
                from tts.qwen_decode import enable_decoder
                self.stats=enable_decoder(self.api)
                print('Talker decoder graph ready',flush=True)
            except Exception:
                import traceback
                traceback.print_exc()

    def render(self,text,style='自然',*,fresh=False):
        import io
        import re
        import soundfile as sf
        from vits_data import digits
        if style not in STYLES or len(text)>150 or not re.search(r'[一-龥a-zA-Z0-9]',text):
            raise ValueError('请输入有效的播报短句')
        path=None if fresh else self.cache.path(text,style)
        cached=self.cache.read(path)
        if cached is not None:
            return cached
        text=re.sub('[0-9]+',digits,text.strip())
        if text[-1] not in '。！？，!?':
            text+=('！' if style=='轻快' else '。')
        with self.lock:
            x=synthesize(self.api,self.voices,text,style)
            if self.fast and not getattr(self,'reported',False):
                print('GPU replay',self.stats,self.api.model.talker.code_predictor.generate.stats,flush=True)
                self.reported=True
        buf=io.BytesIO()
        sf.write(buf,x,24000,format='WAV',subtype='PCM_16')
        result=buf.getvalue()
        try:
            self.cache.save(path,result)
        except OSError as err:
            print('播报缓存写入失败',err,flush=True)
        return result
