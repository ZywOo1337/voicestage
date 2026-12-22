"""同一批验证句，比较使用相同说话人向量的千问原版与微调版。"""
import argparse
import time
import json
import soundfile as sf
from scipy.signal import resample_poly
from tts.qwen_local import (ROOT, STYLES, VoiceClonePromptItem, load_base, restore,
                             torch, np, load_file)


@torch.inference_mode()
def render(api,folder,voices,rows):
    folder.mkdir(parents=True,exist_ok=True)
    for i,style in enumerate(STYLES):
        batch=[r for r in rows if r['style']==style]
        assert len(batch)==5
        if all((folder/(r['key']+'.wav')).exists() for r in batch):
            continue
        torch.manual_seed(42+i)
        start=time.perf_counter()
        prompt=VoiceClonePromptItem(None,voices[style],True,False)
        waves,sr=api.generate_voice_clone(text=[r['text'] for r in batch],language='Chinese',
                    voice_clone_prompt=[prompt],non_streaming_mode=True, max_new_tokens=115,
                    temperature=.75,top_k=30,subtalker_temperature=.8)
        print(folder,style,round(time.perf_counter()-start,2),[round(len(x)/sr,2) for x in waves],flush=True)
        for r,x in zip(batch,waves,strict=True):
            assert sr==24000 and np.isfinite(x).all() and np.max(abs(x))>.005
            sf.write(folder/(r['key']+'.wav'),resample_poly(x,2,3),16000)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--name',default='lora01')
    args=p.parse_args()
    folder=ROOT/args.name
    api=load_base()
    rows=[json.loads(s) for s in (ROOT/'val.jsonl').read_text(encoding='utf8').splitlines()]
    voices=load_file(str(folder/'voices.safetensors'),device='cuda:0')
    render(api,ROOT/'val'/'base',voices,rows)
    voices=restore(api,folder)
    render(api,ROOT/'val'/args.name,voices,rows)


if __name__=='__main__':
    main()
