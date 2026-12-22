"""本地 Whisper 指令微调、固定验证集选模与逐句评测。使用说明见 ASR.md。"""
import argparse
import csv
import hashlib
import json
import random
import time
import wave
from pathlib import Path

import numpy as np

from catalog import prompts
from speech import COMMAND_PROMPT, Recognizer, match_command, set_decoder

RATE = 16000


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf8")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path, allow_silence=False):
    with wave.open(str(path), "rb") as f:
        if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (RATE, 1, 2):
            raise ValueError(f"{path} 应为 16 kHz、单声道、16 位 PCM")
        n = f.getnframes()
        x = np.frombuffer(f.readframes(n), dtype="<i2").astype(np.float32) / 32768
        if len(x) != n or n < RATE * .3 or (not allow_silence and np.max(np.abs(x)) == 0):
            raise ValueError(f"{path} 内容不完整、过短或为空")
        return x


def mix(x, db, rng, background=None):
    """基于整段信号 RMS 生成混音，最后整体衰减，保持原始分量比值。"""
    if background is None:
        z = rng.normal(size=x.shape).astype("float32")
    else:
        # 实录噪声不够长时循环取样。复制片段，避免改写噪声库。
        start = rng.integers(0, max(1, len(background) - len(x) + 1))
        z = np.resize(background[start:], x.shape).astype("float32")
        z -= z.mean()
    norm = np.linalg.norm(z)
    if not norm or not np.linalg.norm(x):
        raise ValueError("语音或选取的噪声片段无有效信号，请检查输入")
    z *= np.linalg.norm(x) / norm * 10 ** (-db / 20)
    y = x + z
    return y / max(1., np.max(np.abs(y)) / .98)


def noisy(x, row, db, seed, background=None):
    # 对同一条语音，在不同模型和信噪比下使用同一段噪声。不同集合和条目使用独立种子。
    name = f"{seed}/{row['split']}/{row['key']}".encode()
    state = int.from_bytes(hashlib.sha256(name).digest()[:8], "little")
    return mix(x, db, np.random.default_rng(state), background)


def colored(x, db, rng, width):
    """宽度随样本变化，覆盖风扇、空调一类偏低频的平稳干扰。"""
    z = np.convolve(rng.standard_normal(len(x)), np.ones(width)/width, mode="same")
    return mix(x, db, rng, z)


def inputs(args, rows):
    """记录训练或测试实际输入。防止相同 WAV 换名重复使用及标注错位。"""
    saved = {}
    index = Path(rows[0]["file"]).parent.parent / "clips.jsonl"
    if index.exists():
        with index.open(encoding="utf8") as f:
            for line in f:
                if line.strip():
                    entry = json.loads(line)
                    saved[entry["key"]] = entry
    fingerprints = {}
    manifest = []
    for row in rows:
        key, path = row["key"], Path(row["file"])
        sha = digest(path)
        data = read(path)
        pcm = hashlib.sha256(data.tobytes()).hexdigest()
        if pcm in fingerprints:
            raise ValueError(f"{fingerprints[pcm]} 与 {key} 的音频完全一致，请重录重复样本")
        fingerprints[pcm] = key
        old = saved.get(key, {})
        if old.get("text", row["text"]) != row["text"] or old.get("sha256", sha) != sha:
            raise ValueError(f"{key} 的录音或台词与采集记录不一致，请核对")
        manifest.append(dict(**row, sha256=sha, pcm=pcm, duration=len(data) / RATE))
    provenance = args.model / "training_pcm.json"
    if provenance.exists():
        trained = set(json.loads(provenance.read_text(encoding="utf8")))
        for r in manifest:
            if r["split"] != "train" and r["pcm"] in trained:
                raise ValueError(f"{r['key']} 已出现于此模型训练集，请重录")
    dump(args.out / "inputs.json", manifest)
    return manifest


def train(args, rows):
    import torch
    import transformers
    from transformers import WhisperProcessor, WhisperForConditionalGeneration

    manifest = inputs(args, rows)
    low = getattr(args,"low",False)
    filtered=getattr(args,"filtered",False)
    if filtered:from noise_frontend import enhance
    if low and not torch.cuda.is_available():
        raise RuntimeError("低频专项训练需要 CUDA")
    seed = args.seed
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    torch.set_num_threads(4)
    model = WhisperForConditionalGeneration.from_pretrained(args.model, local_files_only=True)
    proc = WhisperProcessor.from_pretrained(args.model, local_files_only=True)
    # 必须显式设置分词器前缀。仅将语言传给 from_pretrained 时，部分版本会遗漏语言和任务标记。
    proc.tokenizer.set_prefix_tokens(language="zh", task="transcribe", predict_timestamps=False)
    prefix = proc.tokenizer.prefix_tokens
    if len(prefix) != 4 or proc.tokenizer("测试").input_ids[:4] != prefix:
        raise ValueError("分词器没有正确应用中文转写前缀")
    set_decoder(model)
    # 仅更新最后一个编码块与解码块，保留基础模型的低层特征。
    model.requires_grad_(False)
    model.model.encoder.layers[-1].requires_grad_(True)
    if getattr(args,"strong",False):
        model.model.encoder.layers[-2].requires_grad_(True)
    model.model.decoder.layers[-1].requires_grad_(True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)
    opt = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=args.lr)
    tr = [r for r in rows if r["split"] == "train"]
    va = [r for r in rows if r["split"] == "val"]
    config = dict(vars(args), device=device, torch=torch.__version__,
                  transformers=transformers.__version__, numpy=np.__version__,
                  optimizer="AdamW", optimizer_defaults=opt.defaults,
                  clip_grad_norm=1., prefix_tokens=prefix,
                  augmentation="60% white 0~9 dB" if args.noise else "none",
                  n_train=len(tr), n_val=len(va), total=sum(p.numel() for p in model.parameters()),
                  trainable=sum(p.numel() for p in model.parameters() if p.requires_grad),
                  updated=[k for k, p in model.named_parameters() if p.requires_grad],
                  base_sha256=digest(args.model / "model.safetensors"))
    if getattr(args,"strong",False):
        config.update(augmentation="15% clean, 85% white (80%) or low-pass (20%), -6..4 dB",
                      selection="0.2 clean + 0.2 at 5 dB + 0.6 at 0 dB")
    if low:
        config.update(augmentation="12% clean, 18% white -7..4 dB, 70% low-pass widths 4..15 (1/3 width 9) -9..0 dB",
                      selection="0.1 clean + 0.1 white5 + 0.15 white0 + 0.2 low-3 + 0.45 low-6")
    dump(args.out / "run.json", config)
    inherited = args.model / "training_pcm.json"
    seen = set(json.loads(inherited.read_text(encoding="utf8"))) if inherited.exists() else set()
    seen.update(r["pcm"] for r in manifest if r["split"] == "train")
    # 一次读入，避免录音目录中的重录影响后续轮次。
    audio = {r["key"]: read(r["file"]) for r in rows}

    def epoch_loss(subset, training=False, val_snr=None):
        total = count = 0
        for i in range(0, len(subset), args.batch):
            items = subset[i:i+args.batch]
            xs = []
            for r in items:
                x = audio[r["key"]]
                if training and low:
                    u=rng.random()
                    if u>=.30:
                        width=9 if rng.random()<1/3 else int(rng.integers(4,16))
                        x=colored(x,rng.uniform(-9,0),rng,width)
                    elif u>=.12:
                        x=mix(x,rng.uniform(-7,4),rng)
                elif training and getattr(args,"strong",False):
                    if rng.random()<.85:
                        bg=None
                        if rng.random()<.2:
                            bg=np.convolve(rng.standard_normal(len(x)),np.ones(int(rng.integers(2,10))),mode="same").astype("float32")
                        x=mix(x,rng.uniform(-6,4),rng,bg)
                elif training and args.noise and rng.random() < .6:
                    x = mix(x, rng.uniform(0, 9), rng)
                elif low and val_snr in (-3,-6):
                    key=hashlib.sha256(f"low/{seed}/val/{r['key']}".encode()).digest()
                    x=colored(x,val_snr,np.random.default_rng(int.from_bytes(key[:8],"little")),9)
                elif val_snr is not None:
                    x = noisy(x, r, val_snr, seed)
                xs.append(enhance(x) if filtered else x)
            x = proc.feature_extractor(xs, sampling_rate=RATE, return_tensors="pt").input_features
            tokens = proc.tokenizer([r["text"] for r in items], padding=True, return_tensors="pt")
            # 模型内部右移目标序列，将解码起始符补回。其余特殊标记保留。
            y = tokens.input_ids.masked_fill(tokens.attention_mask.ne(1), -100)[:, 1:]
            if training:
                opt.zero_grad(set_to_none=True)
            loss = model(input_features=x.to(device), labels=y.to(device), use_cache=False).loss
            if not torch.isfinite(loss):
                raise ValueError("损失非有限数，请检查数据和学习率")
            if training:
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
                opt.step()
            n = int(y.ne(-100).sum())
            total += loss.item() * n
            count += n
        return total / count

    best = float("inf")
    with (args.out / "loss.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        robust=getattr(args,"strong",False)
        writer.writerow(["epoch", "train_loss", "val_loss", "seconds", "val_5db_loss", "selection_loss"]+(["val_0db_loss"] if robust else [])+(["low_m3","low_m6"] if low else []))
        for epoch in range(1, args.epochs + 1):
            start = time.monotonic()
            random.shuffle(tr)
            model.train()
            train_loss = epoch_loss(tr, training=True)
            model.eval()
            with torch.inference_mode():
                clean = epoch_loss(va)
                noise = epoch_loss(va, val_snr=5)
                if robust:
                    hard=epoch_loss(va,val_snr=0)
                if low:
                    m3,m6=epoch_loss(va,val_snr=-3),epoch_loss(va,val_snr=-6)
            score = .2*(clean+noise)+.6*hard if robust else (clean + noise) / 2
            if low:score=.1*(clean+noise)+.15*hard+.2*m3+.45*m6
            writer.writerow([epoch, train_loss, clean, time.monotonic()-start, noise, score]+([hard] if robust else [])+([m3,m6] if low else []))
            f.flush()
            extra = f"  0 dB {hard:.4f}" if robust else ""
            print(f"{epoch}/{args.epochs} 训练 {train_loss:.4f}  验证 {clean:.4f}  5 dB {noise:.4f}{extra}", flush=True)
            if score < best:
                best = score
                folder = args.out / "best"
                model.save_pretrained(folder)
                proc.save_pretrained(folder)
                dump(folder / "training_pcm.json", sorted(seen))
                if filtered:dump(folder/"frontend.json",{"stationary":True})
                (args.out / "best_epoch.txt").write_text(str(epoch), encoding="utf8")
    return args.out / "best"


def edit_distance(ref, hyp):
    prev = list(range(len(hyp)+1))
    for i, a in enumerate(ref, 1):
        row = [i]
        for j, b in enumerate(hyp, 1):
            row.append(min(prev[j]+1, row[j-1]+1, prev[j-1]+(a != b)))
        prev = row
    return prev[-1]


def evaluate(args, rows):
    inputs(args, rows)
    backgrounds = sorted(args.noise_dir.glob("*.wav")) if args.noise_dir else []
    if args.noise_dir and not backgrounds:
        raise ValueError("指定噪声目录中没有 WAV 文件")
    context = not getattr(args, "no_context", False)
    engine = Recognizer(args.model, context=context)
    results = []
    with (args.out / "predictions.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["clip", "snr", "expected", "prediction", "correct", "asr_ms",
                    "noise", "command", "match", "command_correct", "char_errors"])
        # 首个条件为原始录音。保留白噪声对照，再逐一测量实录背景声。
        for path in [None] + backgrounds:
            noise_name = path.name if path else "white"
            bg = read(path) if path else None
            for db in ([5, 0] if path else [None, 5, 0]):
                hits = actions = errors = chars = 0
                durations = []
                source = noise_name if db is not None else "clean"
                for r in rows:
                    x = read(r["file"])
                    if db is not None:
                        x = noisy(x, r, db, args.seed, bg)
                    t = time.perf_counter()
                    hyp = engine(x)
                    ms = round(1000*(time.perf_counter()-t))
                    durations.append(ms)
                    post = match_command(hyp)
                    expected = r["text"]
                    ok = hyp == expected
                    action_ok = post["command"] == expected
                    edits = edit_distance(expected, hyp)
                    hits += ok
                    actions += action_ok
                    errors += edits
                    chars += len(expected)
                    w.writerow([r["key"], "clean" if db is None else db, expected, hyp, int(ok), ms,
                                source, post["command"], post["match"], int(action_ok), edits])
                n = len(rows)
                entry = dict(noise=source, snr=db, hits=hits, n=n, accuracy=hits/n, cer=errors/chars,
                             command_hits=actions, command_accuracy=actions/n,
                             mean_asr_ms=round(float(np.mean(durations)), 1),
                             p95_asr_ms=round(float(np.percentile(durations, 95)), 1),
                             max_asr_ms=max(durations))
                print(f"{source} {db if db is not None else ''}  原始 {hits}/{n}  指令 {actions}/{n}",
                      flush=True)
                results.append(entry)
                f.flush()
    dump(args.out / "summary.json",
         dict(model=args.model, model_sha256=digest(args.model / "model.safetensors"),
              split=args.split, seed=args.seed, prompt=COMMAND_PROMPT if context else None,
              noise_sha256={path.name: digest(path) for path in backgrounds}, results=results))
    return results


def selection_score(results):
    """验证集优先满足两个指标，未全部满足时比较最差一项距目标的差值。"""
    margins = [r["accuracy"] - (1. if r["snr"] is None else .8) for r in results]
    return (min(margins), sum(margins), -sum(r["cer"] for r in results))


def reject(args, paths):
    """无指令样本单独评测，只记录模型会触发的动作，不实际下发。"""
    engine = Recognizer(args.model, context=not args.no_context)
    false_accepts = 0
    with (args.out / "rejections.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["clip", "sha256", "text", "match", "command", "false_accept"])
        for path in paths:
            x = read(path, allow_silence=True)
            if len(x) > 15 * RATE:
                raise ValueError(f"{path} 请剪为不超过 15 秒的单条音频")
            info = engine.recognize(x)
            fired = int(bool(info["command"]))
            w.writerow([path.name, digest(path), info["text"], info["match"], info["command"], fired])
            false_accepts += fired
    dump(args.out / "summary.json", dict(
        model=args.model, model_sha256=digest(args.model / "model.safetensors"),
        prompt=None if args.no_context else COMMAND_PROMPT, n=len(paths),
        false_accepts=false_accepts, false_accept_rate=false_accepts / len(paths)))
    print(f"无指令样本中的错误触发 {false_accepts}/{len(paths)}")


def suite(args, rows):
    valid = [r for r in rows if r["split"] == "val"]
    paths = {}
    scores = {}
    with (args.out / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as f:
        table = None
        for tag in ("v0", "v1", "v2"):
            print(f"{tag}  {args.out / tag}", flush=True)
            model = args.model
            if tag != "v0":
                cfg = argparse.Namespace(**vars(args))
                cfg.mode, cfg.out, cfg.noise = "train", args.out / tag, tag == "v2"
                cfg.out.mkdir()
                model = train(cfg, rows)
                paths[tag] = model
            cfg = argparse.Namespace(**vars(args))
            cfg.mode, cfg.out, cfg.model = "eval", args.out / (tag + "_val"), model
            cfg.out.mkdir()
            results = evaluate(cfg, valid)
            if tag != "v0":
                scores[tag] = selection_score(results)
            if table is None:
                table = csv.DictWriter(f, fieldnames=["version", *results[0].keys()])
                table.writeheader()
            for entry in results:
                table.writerow(dict(version=tag, **entry))
            f.flush()
    choice = max(scores, key=scores.get)
    (args.out / "recommended.txt").write_text(str(paths[choice]), encoding="utf8")
    print(f"验证集优先版本 {choice}。请核对 comparison.csv 后再做独立测试。")


def collect(args):
    if args.mode == "reject":
        files = sorted(args.data.glob("*.wav"))
        if not files or args.data.resolve() == Path("data/wav").resolve():
            raise ValueError("请单独指定 --data 无指令测试 WAV 目录，请勿使用正常指令集")
        return files
    splits = ["train", "val"] if args.mode in ("train", "suite") else [args.split]
    wanted = [r for r in prompts() if args.mode == "export"
              or (r["kind"] == "asr" and r["split"] in splits)]
    rows = [dict(r, file=str(args.data / (r["key"]+".wav"))) for r in wanted
            if (args.data / (r["key"]+".wav")).is_file()]
    if not rows or (args.mode != "export" and len(rows) != len(wanted)):
        raise ValueError(f"录音不全，已有 {len(rows)} / {len(wanted)}，请先完成对应采集。")
    return rows


def export(args, rows):
    from vits_data import check_ledger
    rows = check_ledger(args.data.parent, rows)
    for split in ("train", "val", "test"):
        subset = [r for r in rows if r["kind"] == "tts" and r["split"] == split]
        with (args.out / (split+".txt")).open("w", encoding="utf8") as f:
            for r in subset:
                print(Path(r["file"]).as_posix(), r["text"], sep="|", file=f)
    (args.out / "manifest.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False)+"\n" for r in rows), encoding="utf8")
    print(f"{len(rows)} clips")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["train", "eval", "suite", "export", "reject"])
    p.add_argument("--model", type=Path, default=Path("models/base"))
    p.add_argument("--data", type=Path, default=Path("data/wav"))
    p.add_argument("--out", type=Path, required=True, help="新的结果目录，拒绝覆盖历史记录")
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--epochs", type=int, default=5)
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--lr", type=float, default=2e-5)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--noise", action="store_true", help="train 模式使用白噪声增强")
    p.add_argument("--strong", action="store_true", help="强化低信噪比训练并更新最后两层编码块")
    p.add_argument("--low", action="store_true", help="继续强化低频噪声，并在验证集上加入 -3/-6 dB 选模")
    p.add_argument("--filtered",action="store_true",help="在训练和验证中启用平稳噪声抑制")
    p.add_argument("--no-context", action="store_true", help="eval 对照实验，不提供固定指令词表提示")
    p.add_argument("--noise-dir", type=Path, help="eval 或 suite 追加实录噪声测试")
    args = p.parse_args()
    if args.filtered:args.low=True
    if args.low:args.strong=True
    if args.strong and (args.mode!="train" or args.noise):
        p.error("--strong 仅单独用于 train")
    if args.batch < 1 or args.epochs < 1 or not 0 < args.lr < 1 or not 0 <= args.seed < 2**32:
        p.error("请检查批量、轮数、学习率和种子参数")
    if args.mode != "eval" and args.split == "test":
        p.error("独立测试仅可通过 eval --split test 运行")
    if args.mode != "train" and args.noise:
        p.error("--noise 仅用于 train 模式")
    if args.mode not in ("eval", "reject") and args.no_context:
        p.error("--no-context 仅用于 eval 和 reject 模式")
    if args.noise_dir and (args.mode not in ("suite", "eval") or not any(args.noise_dir.glob("*.wav"))):
        p.error("--noise-dir 仅供评测，指定目录中需包含独立的背景声 WAV")
    try:
        rows = collect(args)
        args.out.mkdir(parents=True, exist_ok=False)
        dict(train=train, eval=evaluate, suite=suite, export=export, reject=reject)[args.mode](args, rows)
    except (ValueError, OSError, wave.Error) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
