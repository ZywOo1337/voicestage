"""微调中文 VITS 的说话人与语气条件支路。

按单条录音构造对齐，避免对 padding 做损失。冻结音素编码、后验编码和
HiFi-GAN 主干。用原始音频的后验、文字先验、随机时长和重建梅尔谱联合监督。
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import random
import time
import wave

import numpy as np
import torch
from torch.nn import functional as F
from safetensors.torch import save_file

from vits_data import STYLES, check_ledger
from vits_voice import MODEL_ID, trainable_names, load_model, ids_for, apply_weights

HOP = 256
FFT = 1024
CROP = 32
RATE = 16000


def read_clip(path):
    with wave.open(str(path)) as f:
        if (f.getnchannels(), f.getframerate(), f.getsampwidth()) != (1, RATE, 2):
            raise ValueError(f"{path.name} 需要单声道 16 kHz 16 位 WAV")
        x = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype("float32") / 32768
    if len(x) < HOP*CROP or len(x) > 15*RATE:
        raise ValueError(f"{path.name} 的长度超出 0.512~15 秒")
    peak = float(np.abs(x).max())
    if peak < 0.02 or (np.abs(x) > .995).mean() > .001:
        raise ValueError(f"{path.name} 音量不足或过载，请重录")
    # 只剪首尾静音，保留 100 ms 前后缓冲和句内停顿。
    active = np.where(np.abs(x) > max(.003, .025*peak))[0]
    cropped = x[max(0, active[0]-1600):active[-1]+1600]
    if len(cropped) >= HOP*CROP:
        x = cropped
    return torch.from_numpy(x * (.83 / peak))


def manifest(source, split):
    listing = source / f"{split}.jsonl"
    if listing.exists():
        records = [json.loads(l) for l in listing.read_text(encoding="utf8").splitlines() if l.strip()]
    else:
        from catalog import prompts
        records = [r for r in prompts() if r["kind"] == "tts" and r["split"] == split]
        records = check_ledger(source, records)
    out = []
    for r in records:
        path = source / "wav" / (r["key"] + ".wav")
        if r["kind"] != "tts" or r["split"] != split or path.resolve().parent != (source / "wav").resolve():
            raise ValueError("合成语料清单不匹配")
        if path.is_file():
            out.append(dict(r, path=path))
    return out


def load_rows(source, tok):
    """只打开训练及验证文件，避免从测试录音中选参数。"""
    rows = []
    seen_audio, seen_text = set(), set()
    for split in ("train", "val"):
        batch = manifest(source, split)
        for style in STYLES:
            if not any(r["style"] == style for r in batch):
                raise ValueError(f"缺少 {split} / {style} 的录音")
        for r in batch:
            key = r["key"]
            sha = hashlib.sha256(r["path"].read_bytes()).hexdigest()
            if sha in seen_audio or split == "val" and r["text"] in seen_text:
                raise ValueError(f"{key} 有重复录音或训练与验证文本泄漏")
            seen_audio.add(sha)
            seen_text.add(r["text"])
            x, ids = read_clip(r["path"]), ids_for(tok, r["text"])
            if x.size(0)//HOP < ids.size(-1):
                raise ValueError(f"{key} 语速过快或音频不完整，请重录")
            rows.append(dict(r, sha=sha, x=x, ids=ids))
    return rows


def monotonic_path(scores):
    """每步留在当前符号或前进一格。最优路径经过所有文字位置，首尾固定。"""
    frames, symbols = scores.shape
    if not 0 < symbols <= frames:
        raise ValueError("音频谱帧少于拼音符号数，无法对齐")
    dp = np.full(symbols, -np.inf, dtype=np.float32)
    dp[0] = scores[0, 0]
    move = np.zeros_like(scores, dtype=bool)
    for t in range(1, frames):
        move[t, 1:] = dp[:-1] > dp[1:]
        dp[1:] = np.maximum(dp[:-1], dp[1:])
        dp += scores[t]
    path = np.empty(frames, dtype=np.int64)
    pos = symbols-1
    for t in range(frames-1, -1, -1):
        path[t] = pos
        pos -= int(move[t, pos])
    return path


@torch.no_grad()
def align(z, mu, logs):
    """计算高斯先验下每帧对每个符号的对数似然，省略常数项。"""
    z = z[0].T
    mu, logs = mu[0], logs[0]
    inv = torch.exp(-2*logs)
    scores = -.5 * z.square() @ inv.T + z @ (mu * inv).T
    scores -= (.5 * mu.square() * inv + logs).sum(1)
    return torch.from_numpy(monotonic_path(scores.cpu().numpy())).to(z.device)


class Objective:
    def __init__(self, net):
        from transformers.audio_utils import mel_filter_bank
        self.net = net
        self.window = torch.hann_window(FFT, device=net.device)
        fb = mel_filter_bank(FFT//2+1, 80, 0, RATE/2, RATE, norm="slaney", mel_scale="slaney")
        self.bank = torch.tensor(fb.T, dtype=torch.float32, device=net.device)

    def spec(self, wav):
        pad = (FFT-HOP)//2
        wav = F.pad(wav, (pad, pad), mode="reflect")
        spectrum = torch.stft(wav, FFT, HOP, window=self.window, center=False, return_complex=True)
        return torch.sqrt(spectrum.abs().square() + 1e-6)

    def mel(self, wav):
        return torch.log((self.bank @ self.spec(wav)).clamp_min(1e-5))

    def __call__(self, r, training):
        net = self.net
        wav = r["x"].to(net.device).unsqueeze(0)
        idx = STYLES.index(r["style"])
        g = net.embed_speaker.weight[idx].view(1, -1, 1)
        ids = r["ids"].to(net.device)
        frame_mask = wav.new_ones(1, 1, wav.shape[-1]//HOP)
        text_mask = wav.new_ones(1, 1, ids.shape[-1])
        with torch.no_grad():
            # 后验只提供真实波形的监督信号，条件梯度来自时长、流和生成器。
            enc = net.text_encoder(ids, text_mask.transpose(1, 2))
            z, _, qlogs = net.posterior_encoder(self.spec(wav), frame_mask, g.detach())
        z_prior = net.flow(z, frame_mask, g)
        path = align(z_prior.detach(), enc.prior_means, enc.prior_log_variances)
        mu = enc.prior_means[:, path].transpose(1, 2)
        logs = enc.prior_log_variances[:, path].transpose(1, 2)
        kl = logs - qlogs - .5 + .5*(z_prior-mu).square()*torch.exp(-2*logs)
        kl = kl.sum(1).mean()
        durations = torch.bincount(path, minlength=ids.size(1)).float()[None, None]
        nll = net.duration_predictor(enc.last_hidden_state.transpose(1, 2),
                                     text_mask, g, durations=durations).mean() / ids.size(1)
        # 随机 32 帧的波形重建，验证时取中央，避免扩张整段高采样率波形的显存开销。
        span = z.size(-1)-CROP
        start = random.randint(0, span) if training else span//2
        estimated = net.decoder(z[:, :, start:start+CROP], g).squeeze(1)
        exact = wav[:, start*HOP:(start+CROP)*HOP]
        mel = F.l1_loss(self.mel(estimated), self.mel(exact))
        loss = kl + nll + 45*mel
        if not torch.isfinite(loss):
            raise ValueError(f'{r["key"]} 损失异常，中止并保留已有检查点')
        metrics = [a.detach().item() for a in (loss, kl, nll, mel)]
        return loss, np.array(metrics)


def save(net, folder, metadata):
    folder.mkdir(exist_ok=True, parents=True)
    names = trainable_names(net)
    weights = {n: p.detach().cpu().contiguous() for n,p in net.named_parameters() if n in names}
    save_file(weights, str(folder / "adapter.safetensors"))
    (folder / "adapter.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf8")


@torch.no_grad()
def rank_speakers(net, obj, rows):
    """用训练集自然录音估计初始条件。分数是先验匹配代价，不是音色相似度。"""
    subset = [r for r in rows if r["style"] == "自然"][:2]
    n = net.config.num_speakers
    cost = np.zeros(n)
    for row in subset:
        x = row["x"].to(net.device).unsqueeze(0)
        spec = obj.spec(x)
        ids = row["ids"].to(net.device)
        enc = net.text_encoder(ids, x.new_ones(1, ids.shape[1], 1))
        mu, logs = enc.prior_means, enc.prior_log_variances
        for i in range(0,n,4):
            g = net.embed_speaker.weight[i:i+4].unsqueeze(-1)
            mask = x.new_ones(g.size(0),1,spec.size(-1))
            _, mean, qlogs = net.posterior_encoder(spec.expand(g.size(0),-1,-1),mask,g)
            z = net.flow(mean,mask,g)
            for j in range(len(g)):
                path = align(z[j:j+1],mu,logs)
                prior = logs[0,path].T
                diff = z[j]-mu[0,path].T
                score = prior - qlogs[j] + .5*diff.square()*torch.exp(-2*prior)
                cost[i+j] += score.sum(0).mean().item()/len(subset)
    if not np.isfinite(cost).all():
        raise ValueError("无法估计初始说话人条件")
    return cost


def train(args):
    if args.epochs < 1 or not -1 <= args.init_speaker < 44 or args.lr <= 0 or args.speaker_lr <= 0:
        raise ValueError("轮数、学习率或初始说话人编号无效")
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    net, tok = load_model(args.base, args.device)
    obj = Objective(net)
    rows = load_rows(args.data, tok)
    tr = [r for r in rows if r['split']=="train"]
    val = [r for r in rows if r['split']=="val"]
    anchor, ranking = None, None
    parent = None
    if args.init:
        parent = apply_weights(net, args.init)
        anchor = parent.get("anchor")
        print(f"从 {args.init} 继续微调，重新建立优化器。", flush=True)
    else:
        anchor = args.init_speaker
        if anchor == -1:
            print("正在用自然语气训练片段选择初始声音条件…",flush=True)
            ranking = rank_speakers(net,obj,tr)
            anchor = int(ranking.argmin())
            ranking = ranking.tolist()
            torch.manual_seed(args.seed)
        print(f"初始条件编号 {anchor}",flush=True)
        # 复制同一基础发音人到三个可训练位置。验证时使用相同的语气编号。
        with torch.no_grad():
            weight = net.embed_speaker.weight
            weight[:3].copy_(weight[anchor].clone())
    names = trainable_names(net)
    for n,p in net.named_parameters():
        p.requires_grad_(n in names)
    opt = torch.optim.AdamW([
        {"params":[net.embed_speaker.weight], "lr":args.speaker_lr},
        {"params":[p for n,p in net.named_parameters() if n in names and n != "embed_speaker.weight"],
         "lr":args.lr}], betas=(.8,.99), weight_decay=0)
    args.out.mkdir(parents=True, exist_ok=False)
    desc = dict(base=MODEL_ID, styles=STYLES, args=vars(args), device=str(net.device),
                anchor=anchor, cost_by_speaker=ranking,
                torch=str(torch.__version__), total=sum(p.numel() for p in net.parameters()),
                active=sum(p.numel() for p in net.parameters() if p.requires_grad) - 41*net.config.speaker_embedding_size,
                trained=sorted(names), counts=dict(train=len(tr),val=len(val)), config=net.config.to_dict(),
                clips=[{k:r[k] for k in ("key","sha","style","split","text")} for r in rows])
    (args.out/"run.json").write_text(json.dumps(desc,ensure_ascii=False,indent=2,default=str),encoding="utf8")
    print(f"设备 {net.device}，训练 {len(tr)}，验证 {len(val)}，活跃参数 {desc['active']}",flush=True)
    best, steps = float("inf"), 0
    with (args.out/"loss.csv").open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["epoch","seconds","steps","train","train_kl","train_duration","train_mel",
                         "val","val_kl","val_duration","val_mel"])
        for epoch in range(1,args.epochs+1):
            start=time.perf_counter()
            random.shuffle(tr)
            stats=[]
            for i,r in enumerate(tr):
                opt.zero_grad(set_to_none=True)
                loss, metrics = obj(r, True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(net.parameters(), 3., error_if_nonfinite=True)
                opt.step()
                stats.append(metrics)
                steps+=1
                if i%25==0:
                    print(f"第 {epoch} 轮 {i+1}/{len(tr)}，损失 {metrics[0]:.3f}",flush=True)
            with torch.no_grad(), torch.random.fork_rng(devices=[net.device.index] if net.device.type=="cuda" else []):
                torch.manual_seed(args.seed)
                valid = [obj(r, False)[1] for r in val]
            a,b = np.mean(stats,axis=0), np.mean(valid,axis=0)
            writer.writerow([epoch,round(time.perf_counter()-start,3),steps,*a,*b])
            f.flush()
            meta=dict(base=MODEL_ID,styles=STYLES,steps=steps,epoch=epoch,val=float(b[0]),train_count=len(tr),
                      anchor=anchor)
            if parent:
                meta.update(parent=str(args.init),
                            total_epochs=parent.get("total_epochs",parent["epoch"])+epoch,
                            total_steps=parent.get("total_steps",parent["steps"])+steps)
            save(net,args.out/f"epoch_{epoch:02d}",meta)
            if b[0] < best:
                best=b[0]
                save(net,args.out/"best",meta)
            print(f"第 {epoch} 轮训练损失 {a[0]:.3f}，验证损失 {b[0]:.3f}",flush=True)


def parse(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=Path("data"))
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--base",type=Path,default=Path("models/vits-base"))
    p.add_argument("--init",type=Path,help="基于已有适配权重再训练，重建优化器")
    p.add_argument("--init-speaker",type=int,default=-1,help="-1 从训练录音估计，0~43 指定模型内初始说话人")
    p.add_argument("--device",choices=["cpu","cuda"])
    p.add_argument("--epochs",type=int,default=5)
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--lr",type=float,default=.0002)
    p.add_argument("--speaker-lr",type=float,default=.008)
    return p.parse_args(argv)


if __name__=="__main__":
    train(parse())
