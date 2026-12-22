"""本地中文指令识别。转写和指令匹配分开，保留同音字错误供评测。"""
from functools import lru_cache
import re
from threading import Lock

import numpy as np

from catalog import COMMANDS

# 全词表按固定顺序提供给每一条语音。没有根据当前音频或评测标签筛选候选。
COMMAND_PROMPT = "，".join(c["name"] for c in COMMANDS) + "。"


def has_speech(samples):
    """20 ms 帧能量与频谱门限。拒绝静音、短脉冲、纯音和均匀噪声。"""
    if samples.ndim != 1 or len(samples) < 4800 or not np.isfinite(samples).all():
        return False
    frames = samples[:len(samples) // 320 * 320].reshape(-1, 320)
    rms = np.std(frames, axis=1)
    floor = np.quantile(rms, .1)
    # 需要至少 100 ms 信号，高于背景约 2 dB，且峰值超过 -36.5 dBFS。
    active = frames[rms >= max(.003, floor * 1.26)]
    if np.max(np.abs(samples)) < .015 or len(active) < 5:
        return False
    # 忽略直流和 50 Hz。纯正弦的能量集中在少量频点，白噪声的谱则较平坦。
    spectrum = np.abs(np.fft.rfft(active * np.hanning(320), axis=1)[:, 2:])**2 + 1e-10
    flatness = np.exp(np.log(spectrum).mean(axis=1)) / spectrum.mean(axis=1)
    top3 = np.partition(spectrum, -3, axis=1)[:, -3:].sum(axis=1) / spectrum.sum(axis=1)
    return bool(np.count_nonzero((flatness < .4) & (top3 < .98)) >= 4)


@lru_cache(maxsize=256)
def _phones(text):
    from pypinyin import Style, lazy_pinyin
    return tuple(lazy_pinyin(text, style=Style.TONE3, neutral_tone_with_five=True))


def match_command(text):
    """限固定词表。整句每个音节、声调都相同且候选唯一时才采用同音修正。"""
    if not text:
        return dict(text="", command="", match="none")
    for cmd in COMMANDS:
        if cmd["name"] == text:
            return dict(text=text, command=text, match="exact")
    if re.fullmatch(r"[\u4e00-\u9fff]+", text):
        same = [c['name'] for c in COMMANDS if len(c['name']) == len(text)
                and _phones(c['name']) == _phones(text)]
        if len(same) == 1:
            return dict(text=text, command=same[0], match="homophone")
    return dict(text=text, command="", match="none")


def set_decoder(model):
    """微调与推断共用中文转写前缀，移除基础检查点可能带的英语强制前缀。"""
    cfg = model.generation_config
    cfg.forced_decoder_ids = None
    cfg.language = "zh"
    cfg.task = "transcribe"
    # 旧检查点把解码参数也放入了架构配置。只保留 generation_config 中的值，
    # 防止保存后重载时应用重复的过滤器，或恢复为英语前缀。
    for key in ("max_length", "suppress_tokens", "begin_suppress_tokens", "forced_decoder_ids"):
        setattr(model.config, key, None)


class Recognizer:
    def __init__(self, path, context=True, *, cpu_only=False):
        import torch
        from transformers import WhisperProcessor, WhisperForConditionalGeneration
        from opencc import OpenCC

        torch.set_num_threads(4)
        from pathlib import Path
        self.frontend=None
        if (Path(path)/"frontend.json").is_file():
            from noise_frontend import enhance
            self.frontend=enhance
        self.lock = Lock()
        self.cc = OpenCC('t2s')
        self.proc = WhisperProcessor.from_pretrained(path, local_files_only=True)
        self.model = WhisperForConditionalGeneration.from_pretrained(
            path, local_files_only=True
        ).eval()
        if not cpu_only and torch.cuda.is_available():
            self.model.cuda()
        set_decoder(self.model)
        # Whisper 内部先生成专用过滤器，再调用通用 generate。显式传入这些参数，
        # 避免重载微调模型时通用层从默认值再次追加相同的过滤器。
        self.decode_options = {}
        for key in ("suppress_tokens", "begin_suppress_tokens"):
            self.decode_options[key] = getattr(self.model.generation_config, key)
            setattr(self.model.generation_config, key, None)
        self.prompt = None
        if context:
            ids = self.proc.get_prompt_ids(COMMAND_PROMPT, return_tensors="pt")
            self.prompt = ids.to(self.model.device)

    def __call__(self, x):
        """返回简体中文转写，去掉标点和空格，不做同音字修正。"""
        import torch
        x = np.asarray(x, dtype=np.float32)
        if not has_speech(x):
            return ""
        with self.lock, torch.inference_mode():
            if self.frontend is not None:x=self.frontend(x)
            inputs = self.proc(x, sampling_rate=16000, return_tensors="pt",
                               return_attention_mask=True)
            ids = self.model.generate(**inputs.to(self.model.device), max_new_tokens=20,
                                      do_sample=False, num_beams=1, prompt_ids=self.prompt,
                                      **self.decode_options)
            value = self.proc.batch_decode(ids, skip_special_tokens=True)[0]
            return re.sub(r"[^\u4e00-\u9fff0-9a-zA-Z]", "", self.cc.convert(value))

    def recognize(self, x):
        return match_command(self(x))


def varying_spectrum(x):
    """Reject steady colored noise whose frame energy alone can look speech-like."""
    if x.ndim!=1 or len(x)<4800 or not np.isfinite(x).all():return False
    frames=np.lib.stride_tricks.sliding_window_view(x,960)[::480]
    power=np.abs(np.fft.rfft(frames*np.hanning(960)))[:,2:]**2
    # The strongest transient bins carry syllable and harmonic changes.
    # Compare the peak with the energy over the entire clip at that frequency.
    share=power.max(axis=0)/(power.sum(axis=0)+1e-9)
    strongest=np.partition(share,-4)[-4:].mean()
    score=-(len(frames)-1)*np.log(max(1e-9,1-strongest))
    return bool(score>=15)


def low_frequency_noise(x):
    """Estimate the stationary floor from lower energy frames, independent of command."""
    if len(x)<4800:return False
    frames=x[:len(x)//320*320].reshape(-1,320)
    e=np.var(frames,axis=1)
    quiet=np.quantile(e,.25)
    if quiet < max(1e-6,.04*np.quantile(e,.90)):return False
    bins=np.abs(np.fft.rfft(frames[e<=quiet]*np.hanning(320),axis=1))**2
    return bool(bins[:,1:31].sum()> .55*bins[:,1:].sum())


class AdaptiveRecognizer:
    """Select one fine-tuned encoder/decoder before decoding, never from the transcript."""
    def __init__(self,base,filtered,*,cpu_only=False):
        self.normal=Recognizer(base,cpu_only=cpu_only)
        self.low=Recognizer(filtered,cpu_only=cpu_only)
    def __call__(self,x):
        if not varying_spectrum(x):return ""
        return self.low(x) if low_frequency_noise(x) else self.normal(x)
    def recognize(self,x):
        if not varying_spectrum(x):return dict(text="",command="",match="none",branch="stationary")
        use_low=low_frequency_noise(x)
        out=(self.low if use_low else self.normal).recognize(x)
        out['branch']='filtered' if use_low else 'normal'
        return out
