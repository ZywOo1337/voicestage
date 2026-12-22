from pathlib import Path
import json
import torch
import soundfile as sf
from qwen_tts import Qwen3TTSTokenizer

ROOT = Path("runs/qwen")

def main():
    torch.set_num_threads(3)
    tokenizer = Qwen3TTSTokenizer.from_pretrained("models/qwen/speech_tokenizer",device_map="cuda:0")
    for split in ("train","val"):
        rows=[json.loads(s) for s in (ROOT/f"{split}.jsonl").read_text(encoding="utf8").splitlines()]
        rows.sort(key=lambda r:r['duration'])
        with (ROOT/f'{split}_codes.jsonl').open('w',encoding='utf8') as f:
            for i in range(0,len(rows),4):
                batch=rows[i:i+4]
                waves=[sf.read(r['audio'],dtype='float32') for r in batch]
                assert all(sr==24000 for x,sr in waves)
                codes=tokenizer.encode([x for x,sr in waves],sr=24000).audio_codes
                for r,c in zip(batch,codes,strict=True):
                    assert c.size(1)==16 and abs(c.size(0)-r['duration']*12.5)<2
                    print(json.dumps(dict(r,audio_codes=c.cpu().tolist()),ensure_ascii=False),file=f)
                if i%40==0:print(split,i,c.shape,flush=True)
        print(split,len(rows),'peak MiB',int(torch.cuda.max_memory_allocated()/2**20),flush=True)

if __name__=='__main__':
    main()
