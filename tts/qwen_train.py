"""单卡参数高效训练。按 Qwen3-TTS 非流式中文推理序列构造下一帧预测任务。"""
import argparse
import csv
import json
import random
import time
import hashlib
from pathlib import Path
import soundfile as sf
import torch
from torch.nn.utils.rnn import pad_sequence
from torch.nn import functional as F
from safetensors.torch import save_file
from tts.qwen_local import model_dirs,ROOT,STYLES,load_base,adapt,adapter


def rows(split):
    records = [json.loads(s) for s in (ROOT/f'{split}_codes.jsonl').read_text(encoding='utf8').splitlines()]
    for r in records:
        assert r['split']==split and r['style'] in STYLES
    return records


@torch.no_grad()
def voices_for(api,train):
    result,refs={},{}
    for style in STYLES:
        group = sorted([r for r in train if r['style']==style and 3.1<=r['duration']<=5],key=lambda r:r['key'])[:8]
        vectors=[]
        for r in group:
            y,sr=sf.read(r['audio'],dtype='float32')
            vectors.append(api.model.extract_speaker_embedding(y,sr).float())
        result[style]=torch.stack(vectors).mean(0).to(api.model.dtype).clone()
        refs[style]=[r['key'] for r in group]
    return result,refs


@torch.no_grad()
def features(api,r,voice):
    t=api.model.talker
    cfg=api.model.config
    c=cfg.talker_config
    def ids(a): return torch.tensor(a,device=t.device,dtype=torch.long)
    ce=t.get_input_embeddings()
    def project(x):return t.text_projection(t.get_text_embeddings()(x))
    # 对齐官方 Chinese + x_vector_only_mode + non_streaming_mode，0.6B 需 2048→1024 投影。
    text=api._tokenize_texts([api._build_assistant_text(r['text'])])[0][0,:-5]
    te=project(text)
    bos,eos,pad=project(ids([cfg.tts_bos_token_id,cfg.tts_eos_token_id,cfg.tts_pad_token_id]))
    control=ce(ids([c.codec_think_id,c.codec_think_bos_id,c.codec_language_id['chinese'],c.codec_think_eos_id]))
    blank,start=ce(ids([c.codec_pad_id,c.codec_bos_id]))
    prefix=torch.cat([te[:3],control+pad,(voice+pad)[None],(bos+blank)[None],te[3:]+blank,
                      (eos+blank)[None],(pad+start)[None]])
    codes=ids(r['audio_codes'])
    audio=ce(codes[:,0])+pad
    for i,emb in enumerate(t.code_predictor.get_input_embeddings()):
        audio=audio+emb(codes[:,i+1])
    x=torch.cat([prefix,audio])
    labels=torch.cat([ids([-100]*(len(prefix)-1)),codes[:,0],ids([c.codec_eos_token_id])])
    assert x.size(0)==labels.size(0)
    return x,labels


def loss_for(t,items):
    x,y=zip(*items)
    x=pad_sequence(x,batch_first=True)
    y=pad_sequence(y,batch_first=True,padding_value=-100)
    # 右侧补零，因果注意力不会让有效位置看到补齐帧。
    h=t.model(inputs_embeds=x,use_cache=False,return_dict=True).last_hidden_state
    keep=y!=-100
    return F.cross_entropy(t.codec_head(h[keep]).float(),y[keep])


@torch.no_grad()
def evaluate(t,valid,batch):
    losses=[]
    for i in range(0,len(valid),batch):
        block=valid[i:i+batch]
        losses.append(loss_for(t,block).item()*len(block))
    return sum(losses)/len(valid)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--size',choices=['0.6B','1.7B'],default='0.6B')
    p.add_argument('--out',type=Path)
    p.add_argument('--epochs',type=int,default=5)
    p.add_argument('--batch',type=int,default=4)
    args=p.parse_args()
    random.seed(42)
    torch.manual_seed(42)
    tr,va=rows('train'),rows('val')
    assert len(tr)==229 and len(va)==15
    for key in ['key','text','pcm']:
        assert not {r[key] for r in tr}&{r[key] for r in va}
    print('loading',torch.cuda.get_device_name(),flush=True)
    root=model_dirs(args.size)[1]
    dest=args.out or root/'lora01'
    if dest.exists():
        raise FileExistsError(dest)
    api=load_base(args.size)
    t=api.model.talker
    print('loaded',api.model.dtype,t.device,flush=True)
    # 声码器仅供合成使用，训练时无需驻留。
    api.model.speech_tokenizer=None
    voices,refs=voices_for(api,tr)
    print('references',refs,flush=True)
    train,valid=[[features(api,r,voices[r['style']]) for r in data] for data in [tr,va]]
    cfg=dict(layers=8,rank=8,alpha=16,projections=['q_proj','v_proj'],lr=.00015,
             epochs=args.epochs,batch=args.batch,seed=42,refs=refs,train=len(tr),val=len(va),
             objective='first codec and EOS cross entropy',base=f'Qwen/Qwen3-TTS-12Hz-{args.size}-Base',
             revision=json.loads((root/'repo.json').read_text())['sha'],device=torch.cuda.get_device_name())
    adapt(t,cfg)
    params=adapter(t)
    cfg['trainable']=sum(p.numel() for p in params.values())
    opt=torch.optim.AdamW(params.values(),lr=cfg['lr'],weight_decay=.01)
    dest.mkdir(parents=True,exist_ok=False)
    (dest/'train.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf8')
    save_file({k:v.contiguous().cpu() for k,v in voices.items()},str(dest/'voices.safetensors'))
    best=evaluate(t,valid,args.batch)
    print('baseline',best,'parameters',cfg['trainable'],flush=True)
    with (dest/'loss.csv').open('w',newline='') as f:
        log=csv.writer(f)
        log.writerow(['epoch','train','val','peak_mb','seconds'])
        log.writerow([0,'',best,round(torch.cuda.max_memory_allocated()/2**20),0])
        f.flush()
        for epoch in range(1,args.epochs+1):
            start=time.perf_counter()
            random.shuffle(train)
            losses=[]
            for i in range(0,len(train),args.batch):
                block=train[i:i+args.batch]
                opt.zero_grad(set_to_none=True)
                loss=loss_for(t,block)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(params.values(),1.,error_if_nonfinite=True)
                opt.step()
                if i==0:
                    print('updated',epoch,loss.item(),sum(float(v.detach().norm()) for k,v in params.items() if k.endswith('.b')),flush=True)
                losses.append(loss.item()*len(block))
            score=evaluate(t,valid,args.batch)
            record=[epoch,sum(losses)/len(train),score,round(torch.cuda.max_memory_allocated()/2**20),round(time.perf_counter()-start,2)]
            print(record,flush=True)
            log.writerow(record)
            f.flush()
            state={k:v.detach().cpu().contiguous() for k,v in params.items()}
            save_file(state,str(dest/f'epoch{epoch}.safetensors'))
            if score<best:
                best=score
                save_file(state,str(dest/'best.safetensors'))
                (dest/'best_epoch.txt').write_text(str(epoch))


if __name__=='__main__':
    main()
