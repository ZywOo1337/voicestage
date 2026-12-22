"""本地读取 LoRA 微调记录。只向主控提供统计值，不返回训练文本或录音。"""
import csv
import hashlib
import io
import json
import re
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def normalize(text):
    from vits_data import digits
    text = re.sub('[0-9]+', digits, text.lower())
    return re.sub(r'[\W_]+', '', text)


class VoiceEvidence:
    def __init__(self, size):
        folder = ROOT / 'runs' / {'0.6B':'qwen','1.7B':'qwen17'}[size] / 'lora01'
        config = json.loads((folder/'train.json').read_text(encoding='utf8'))
        best = int((folder/'best_epoch.txt').read_text())
        weights = (folder/'best.safetensors').read_bytes()
        if weights != (folder/f'epoch{best}.safetensors').read_bytes():
            raise ValueError('最佳轮权重与训练记录不一致')
        with (folder/'loss.csv').open(encoding='utf8') as f:
            losses = [dict(epoch=int(r['epoch']), val=round(float(r['val']), 4),
                           train=round(float(r['train']), 4) if r['train'] else None)
                      for r in csv.DictReader(f)]
        path = ROOT / 'runs/qwen/train_codes.jsonl'
        with path.open(encoding='utf8') as f:
            rows = [json.loads(line) for line in f if line.strip()]
        if len(rows) != config['train'] or any(r['split'] != 'train' for r in rows):
            raise ValueError('训练清单与配置不一致')
        self.sentences = {normalize(r['text']) for r in rows}
        self.pcm = {r['pcm'] for r in rows}
        self.summary = dict(base=config['base'].split('/')[-1], device=config['device'],
                            count=len(rows), seconds=round(sum(r['duration'] for r in rows)),
                            styles={style:sum(r['style']==style for r in rows) for style in config['refs']},
                            trainable=config['trainable'], epochs=config['epochs'], best=best,
                            losses=losses, validation=config['val'], rank=config['rank'])

    def headers(self, text, buf):
        with wave.open(io.BytesIO(buf)) as f:
            pcm = f.readframes(f.getnframes())
        sha = hashlib.sha256(pcm).hexdigest()
        return {'X-Training-Match': 'yes' if normalize(text) in self.sentences else 'no',
                'X-PCM-Match': 'yes' if sha in self.pcm else 'no',
                'X-PCM-ID': sha[:12]}
