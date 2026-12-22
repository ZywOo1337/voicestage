"""本地中文多说话人 VITS，基础模型和个人微调参数分开存放。"""
import io
import hashlib
import json
import re
import threading
import wave
from pathlib import Path

import torch
from safetensors.torch import load_file
from vits_data import STYLES, phones

PROJECTIONS = ("decoder.cond", "duration_predictor.cond")
MODEL_ID = "BricksDisplay/vits-cmn@3265ca20151fb9c79fa00c8f3874cacb2c15b2ce"


def trainable_names(net):
    """仅选取条件支路，避免用数分钟语料重学声码器和文字编码器。"""
    return {n for n, _ in net.named_parameters()
            if n == "embed_speaker.weight" or n.startswith(PROJECTIONS)
            or n.startswith("flow.flows.") and n.endswith("wavenet.cond_layer.bias")}


def load_model(base, device=None):
    from transformers import VitsModel, VitsTokenizer
    if not (Path(base) / "model.safetensors").is_file():
        raise FileNotFoundError("缺少基础模型，请运行 python -m tts.fetch")
    if torch.get_num_threads() > 4:
        torch.set_num_threads(4)
    net, report = VitsModel.from_pretrained(
        base, local_files_only=True, use_safetensors=True, output_loading_info=True)
    if any(report.values()):
        raise ValueError(f"VITS 预训练权重不匹配 {report}")
    if (net.config.sampling_rate, net.config.num_speakers) != (16000, 44):
        raise ValueError("需要 16 kHz、44 人的中文 VITS 模型")
    tok = VitsTokenizer.from_pretrained(base, local_files_only=True)
    return net.eval().to(device or ("cuda" if torch.cuda.is_available() else "cpu")), tok


def ids_for(tok, text, *, spoken=False, spacing="joined", boundary=False):
    payload = phones(text)
    if spoken:
        # 数量短语中的“一”变调。保留“第一”、单读数字和连续报数的本调。
        payload = re.sub(r"(?<!dì)yī(?=shàn|duàn|cì|jiàn|kuài|gè|dào|bàn|tiào|biàn|zhèn|xià|wèi)", "yí", payload)
        payload = re.sub(r"(?<!dì)yī(?=zhǎn|shēng|fēn|tiáo|bēi|zhāng|běn|tái|jiān|quān|duǒ|zhī|zǔ|tiān|nián)", "yì", payload)
        if spacing != "joined":
            from pypinyin import lazy_pinyin
            from vits_data import digits
            han = re.sub("[^一-龥]", "", re.sub("[0-9]+", digits, text))
            sizes = [len(v) for v in lazy_pinyin(han)]
            if sum(sizes) == len(payload):
                cuts = []
                pos = 0
                for size in sizes:
                    cuts.append(payload[pos:pos+size])
                    pos+=size
                n = {"syllable":1,"pairs":2,"groups":3}[spacing]
                payload = " ".join("".join(cuts[j:j+n]) for j in range(0,len(cuts),n))
    if set(payload) - set(tok.get_vocab()):
        raise ValueError("存在词表外拼音 " + str(set(payload) - set(tok.get_vocab())))
    ids = tok(payload, return_tensors="pt").input_ids
    if boundary:
        space = tok.get_vocab()[" "]
        return torch.cat([ids.new_tensor([[0,space]]),ids,ids.new_tensor([[space,0]])],dim=1)
    return ids


def apply_weights(net, folder):
    info = json.loads((folder / "adapter.json").read_text(encoding="utf8"))
    if info.get("base") != MODEL_ID or info.get("styles") != list(STYLES) or info.get("steps", 0) < 1:
        raise ValueError("个性化权重与模型、语气编号或训练记录不匹配")
    params = load_file(str(folder / "adapter.safetensors"))
    if set(params) != trainable_names(net) or not all(torch.isfinite(v).all() for v in params.values()):
        raise ValueError("个性化权重内容不完整或含无效数值")
    net.load_state_dict(params, strict=False)
    return info


def check_durations(module, inputs, outputs):
    # 限制异常时长，防止损坏的微调参数导致波形张量过大。
    if not torch.isfinite(outputs).all() or outputs.exp().ceil().sum().item() > 900:
        raise ValueError("合成预测时长异常，请缩短反馈或检查模型")


class Voice:
    def __init__(self, base, tuned=None):
        self.net, self.tok = load_model(base)
        self.lock = threading.Lock()
        self.tuned = bool(tuned and Path(tuned).is_dir())
        self.metadata = apply_weights(self.net, Path(tuned)) if self.tuned else {}
        self.prosody = None
        if self.tuned and (Path(tuned)/"prosody.json").is_file():
            profile = json.loads((Path(tuned)/"prosody.json").read_text(encoding="utf8"))
            for style in STYLES:
                s = profile[style]
                if not (.55 <= s["rate"] <= 1.4 and 0 <= s["pause_ms"] <= 600
                        and .1 <= s["noise"] <= .9 and 0 <= s["duration_noise"] <= .8):
                    raise ValueError("语速或停顿参数超出范围")
                if s.get("spacing","joined") not in {"joined","syllable","pairs","groups"} or not isinstance(s.get("boundary",False),bool):
                    raise ValueError("拼音分隔配置无效")
                if not .9 <= s.get("tempo",1) <= 1.30:
                    raise ValueError("语速调整系数超出范围")
            self.prosody = profile
        self.net.duration_predictor.register_forward_hook(check_durations)
        self.color = None
        self.listener = None
        if self.tuned and (Path(tuned)/"color.json").is_file():
            from tts.color import Color
            self.color = Color(self.net.device,Path(tuned))
            if any(c.get('retry') for c in self.color.config.values()):
                from tts.measure_voice import transcription
                self.listener = transcription()

    def _phrases(self, text, idx, config):
        """按意群预测时长，保留模型生成的声调。只在标点处衔接音频。"""
        from tts.prosody import phrases, join_clips, adjust_tempo
        self.net.speaking_rate = config["rate"]
        self.net.noise_scale = config["noise"]
        self.net.noise_scale_duration = config["duration_noise"]
        chunks = []
        for part, gap in phrases(text, config["pause_ms"]):
            ids = ids_for(self.tok, part, spoken=True, spacing=config.get("spacing","joined"),
                          boundary=config.get("boundary",False)).to(self.net.device)
            y = self.net(input_ids=ids, speaker_id=idx if self.tuned else 0).waveform[0].cpu()
            chunks.append((y.numpy(),gap))
        audio = join_clips(chunks)
        if config.get("tempo",1)!=1:
            # 与离线候选试听使用同样的 16 位 PCM 输入，避免波形对齐选择不同的帧。
            pcm = (audio*32767).astype("<i2").astype("float32")/32768
            audio = adjust_tempo(pcm,config["tempo"])
        return torch.from_numpy(audio)

    def _colored(self, text, idx, y):
        from rapidfuzz.distance import Levenshtein
        from vits_data import digits
        style = STYLES[idx]
        expected = re.sub('[^一-龥]', '', re.sub('[0-9]+',digits,text))
        devices = [self.net.device.index] if self.net.device.type == 'cuda' else []
        seed = 42+int(hashlib.sha256(text.encode()).hexdigest()[:6],16)
        best = None
        # 比较的是已知待播报文本，不能读取任何同句参考音频。
        with torch.random.fork_rng(devices=devices):
            for attempt in range(1+int(self.color.config[style].get('retry',0))):
                if attempt:
                    cfg = self.prosody[style].copy()
                    if attempt == 1:
                        cfg.update(tempo=1.02,noise=.36,duration_noise=.08)
                    else:
                        cfg.update(tempo=1.08,spacing='syllable',rate=.93,noise=.46,duration_noise=.15)
                    torch.manual_seed(seed+attempt)
                    y = self._phrases(text,idx,cfg)
                torch.manual_seed(seed)
                pcm = (y.clamp(-1,1)*32767).short().float().numpy()/32768
                clip = self.color.convert(pcm,style)
                if not self.listener or not expected:
                    return torch.from_numpy(clip)
                hyp = re.sub('[^一-龥]', '', self.listener(clip))
                score = Levenshtein.distance(expected,hyp)
                if best is None or score < best[0]:
                    best = score,torch.from_numpy(clip)
                if score == 0:
                    break
        return best[1]

    @torch.inference_mode()
    def render(self, text, style="自然"):
        if len(text) > 150:
            raise ValueError("请缩短反馈")
        with self.lock:
            idx = STYLES.index(style)
            if self.prosody is not None:
                y = self._phrases(text,idx,self.prosody[style])
            else:
                # 历史检查点和基线的合成方式保持一致。
                ids = ids_for(self.tok, text).to(self.net.device)
                self.net.speaking_rate = (1.12, 1.19, 1.04)[idx]
                self.net.noise_scale = (0.42, 0.54, 0.38)[idx]
                self.net.noise_scale_duration = 0.1
                y = self.net(input_ids=ids, speaker_id=idx if self.tuned else 0).waveform[0].cpu()
            if self.color is not None:
                y = self._colored(text,idx,y)
        if not y.numel() or not y.isfinite().all():
            raise ValueError("合成波形无效")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", ""))
            f.writeframes((y.clamp(-1, 1)*32767).short().numpy().tobytes())
        return buf.getvalue()
