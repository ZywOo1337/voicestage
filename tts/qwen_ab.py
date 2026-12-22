"""两版 LoRA 在相同文本、种子和在线推理路径下逐句合成，不计模型加载与文件读写。"""
import argparse
import json
import time
from pathlib import Path
import soundfile as sf
from scipy.signal import resample_poly
from tts.qwen_local import QwenVoice, synthesize, model_dirs, torch
from tts.qwen_warm import SAMPLES

OUT=Path('runs/qwen17')
LABELS={'0.6B':'previous','1.7B':'best'}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('size',choices=LABELS)
    p.add_argument('--warm',action='store_true',help='生成课堂固定播报缓存')
    args=p.parse_args()
    torch.manual_seed(42)
    print('loading',args.size,flush=True)
    voice=QwenVoice(args.size)
    def generate(text,style,seed):
        torch.manual_seed(seed)
        torch.cuda.synchronize()
        start=time.perf_counter()
        wav=synthesize(voice.api,voice.voices,text,style)
        torch.cuda.synchronize()
        return wav,round(time.perf_counter()-start,4)
    generate('现在开始试听。','自然',41)
    for split in ['test','val']:
        folder=OUT/split/LABELS[args.size]
        folder.mkdir(parents=True,exist_ok=True)
        rows=[json.loads(s) for s in Path(f'runs/voice01/{split}.jsonl').read_text(encoding='utf8').splitlines()]
        assert len(rows)=={'test':18,'val':15}[split]
        timings=[]
        for i,r in enumerate(rows):
            assert r['split']==split
            wav,seconds=generate(r['text'],r['style'],42+i)
            sf.write(folder/(r['key']+'.wav'),resample_poly(wav,2,3),16000,subtype='PCM_16')
            timings.append(dict(key=r['key'],seed=42+i,seconds=seconds,duration=len(wav)/24000))
            print(split,r['key'],seconds,round(len(wav)/24000,2),flush=True)
        result=dict(model=args.size,epoch=int((model_dirs(args.size)[1]/'lora01/best_epoch.txt').read_text()),
                    peak_mib=round(torch.cuda.max_memory_allocated()/2**20),decoder=voice.stats,
                    residual=voice.api.model.talker.code_predictor.generate.stats if voice.fast else None,
                    timings=timings)
        (folder/'speed.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    if args.warm:
        for style,phrases in SAMPLES.items():
            for phrase in phrases:
                print('warm',phrase,len(voice.render(phrase,style)),flush=True)
    print('done',flush=True)


if __name__=='__main__':
    main()
