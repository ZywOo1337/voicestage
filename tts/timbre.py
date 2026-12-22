"""在训练集上优化合成音的说话人特征，保持原有音素和时长预测。"""
import argparse
import csv
import hashlib
import random
import shutil
from pathlib import Path
import torch
from torch import nn
from torch.nn import functional as F
from transformers.audio_utils import mel_filter_bank
from tts.train import Objective, load_rows, save
from vits_voice import Voice, STYLES, ids_for, trainable_names
from tts.prosody import phrases

FRAMES = 96
SIZE = 256*FRAMES


class Encoder(nn.Module):
    """Resemblyzer 0.1.4 的固定声纹网络。保持 input 到 embedding 的梯度。"""
    def __init__(self):
        super().__init__()
        self.lstm = nn.LSTM(40,256,3,batch_first=True)
        self.linear = nn.Linear(256,256)
        path = Path('models/voice-qa/voice.pt')
        if hashlib.sha256(path.read_bytes()).hexdigest() != '39373b86598fa3da9fcddee6142382efe09777e8d37dc9c0561f41f0070f134e':
            raise ValueError('声纹训练权重校验失败')
        params = torch.load(path,map_location='cpu',weights_only=True)['model_state']
        self.load_state_dict({k:v for k,v in params.items() if not k.startswith('similarity_')})
        self.requires_grad_(False)
        self.register_buffer('window', torch.hann_window(400))
        bank = mel_filter_bank(201,40,0,8000,16000,norm='slaney',mel_scale='slaney')
        self.register_buffer('bank', torch.tensor(bank,dtype=torch.float32))

    def forward(self,x):
        x = normalize(x)
        mel = torch.stft(x,400,160,window=self.window,return_complex=True).abs().square().transpose(1,2) @ self.bank
        _,(h,_) = self.lstm(mel)
        return F.normalize(self.linear(h[-1]).relu(),dim=1)


def normalize(x):
    return .075*x / x.square().mean(-1,keepdim=True).clamp_min(1e-7).sqrt()


def crop(x,size):
    if x.size(-1)<size:
        x = torch.cat([x]*((size+x.size(-1)-1)//x.size(-1)),dim=-1)
    start = (x.size(-1)-size)//2
    return x[...,start:start+size]


@torch.no_grad()
def prepare(voice,rows,encoder,obj):
    net = voice.net
    ids,prior,real = [],[],[]
    def capture(module,inputs):
        prior.append(crop(inputs[0],FRAMES).clone())
    handle = net.flow.register_forward_pre_hook(capture)
    try:
        for r in rows:
            cfg = voice.prosody[r['style']]
            text = max(phrases(r['text'],cfg['pause_ms']),key=lambda v:len(v[0]))[0]
            idx = STYLES.index(r['style'])
            net.speaking_rate,net.noise_scale,net.noise_scale_duration = cfg['rate'],cfg['noise'],cfg['duration_noise']
            seq = ids_for(voice.tok,text,spoken=True,spacing=cfg['spacing'],boundary=cfg['boundary'])
            net(input_ids=seq.to(net.device),speaker_id=idx)
            ids.append(idx)
            real.append(crop(r['x'],SIZE))
    finally:
        handle.remove()
    ref = torch.stack(real).to(net.device)
    target = F.normalize(torch.cat([encoder(x) for x in ref.split(32)]).mean(0),dim=0)
    spectrum = obj.mel(normalize(ref)).mean((0,2))
    return torch.tensor(ids,device=net.device),torch.cat(prior),target,spectrum


def synth(net,idx,prior):
    g = net.embed_speaker.weight[idx].unsqueeze(-1)
    mask = prior.new_ones(len(idx),1,FRAMES)
    return net.decoder(net.flow(prior,mask,g,reverse=True),g).squeeze(1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--init',type=Path,default=Path('runs/voice02/best'))
    p.add_argument('--data',type=Path,default=Path('runs/voice01'))
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--epochs',type=int,default=6)
    p.add_argument('--batch',type=int,default=5)
    args = p.parse_args()
    torch.manual_seed(42)
    random.seed(42)
    voice = Voice('models/vits-base',args.init)
    net = voice.net.requires_grad_(False)
    encoder = Encoder().to(net.device)
    obj = Objective(net)
    rows = [r for r in load_rows(args.data,voice.tok) if r['split']=='train']
    print('训练录音',len(rows),net.device,flush=True)
    ids,prior,target,spectrum = prepare(voice,rows,encoder,obj)
    with torch.no_grad():
        anchor = torch.cat([obj.mel(normalize(synth(net,i,z))) for i,z in zip(ids.split(args.batch),prior.split(args.batch))])
    names = trainable_names(net)
    others = [v for k,v in net.named_parameters() if k in names and k.startswith(('decoder.', 'flow.'))]
    for v in others+[net.embed_speaker.weight]:
        v.requires_grad_(True)
    opt = torch.optim.AdamW([dict(params=[net.embed_speaker.weight],lr=.0015),dict(params=others,lr=.00009)],
                             betas=(.8,.99),weight_decay=0)
    args.out.mkdir(parents=True,exist_ok=False)
    steps = 0
    with (args.out/'loss.csv').open('w',newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['epoch','steps','speaker','mel_distance','spectrum_distance'])
        for epoch in range(1,args.epochs+1):
            metrics = []
            for ix in torch.randperm(len(rows),device=net.device).split(args.batch):
                opt.zero_grad(set_to_none=True)
                x = synth(net,ids[ix],prior[ix])
                cos = (encoder(x) @ target).mean()
                mel = obj.mel(normalize(x))
                delta = F.l1_loss(mel,anchor[ix])
                distance = F.l1_loss(mel.mean((0,2)),spectrum)
                loss = 10*(1-cos) + .48*delta + .65*distance
                loss.backward()
                nn.utils.clip_grad_norm_(net.parameters(),2.,error_if_nonfinite=True)
                opt.step()
                steps += 1
                metrics.append(torch.stack([cos,delta,distance]).detach())
            stats = torch.stack(metrics).mean(0).tolist()
            print(epoch,steps,stats,flush=True)
            writer.writerow([epoch,steps,*stats])
            f.flush()
            dest = args.out/f'epoch_{epoch:02d}'
            meta = {k:v for k,v in voice.metadata.items() if k in ('base','styles','anchor')}
            meta.update(epoch=epoch,steps=steps,parent=str(args.init),train_count=len(rows),
                        total_epochs=voice.metadata['total_epochs']+epoch,total_steps=voice.metadata['total_steps']+steps,
                        objective='speaker_cosine + mel_anchor + spectrum',seed=42)
            save(net,dest,meta)
            shutil.copyfile(args.init/'prosody.json',dest/'prosody.json')


if __name__=='__main__':
    main()
