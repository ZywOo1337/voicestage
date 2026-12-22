"""生成可离线打开的配对盲听练习与逐句合成耗时记录。"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import random
import shutil
from time import perf_counter
import wave

import torch

from tts.train import manifest
from vits_data import STYLES
from vits_voice import Voice


def make_pack(args):
    if not (args.tuned / "adapter.json").is_file():
        raise ValueError("请提供已经过声音微调的检查点目录")
    if not 1 <= args.per_style <= 6:
        raise ValueError("每种语气选择 1~6 条")
    ref = next((r for r in manifest(args.data, "train") if r["style"] == "自然"), None)
    if not ref:
        raise ValueError("至少需要一条自然语气训练录音作为参照")
    rows = manifest(args.data, args.split)
    samples = []
    for style in STYLES:
        group = [r for r in rows if r["style"] == style]
        if len(group) < args.per_style:
            raise ValueError(f"请补录 {args.split} 中的 {style} 语料，或减少 --per-style")
        # 开发阶段也使用固定顺序选择文本，避免挑选好听的样本。
        for r in group[:args.per_style]:
            samples.extend((r, name) for name in ("base", "tuned"))
    model = {"base": Voice(args.base), "tuned": Voice(args.base,args.tuned)}
    # 新版的停顿和语速也应用到基线，避免听者单凭停顿判断版本。
    model["base"].prosody = model["tuned"].prosody
    # 两个版本各预热一次，计时包含拼音和 WAV 编码，不含模型加载或播音。
    for v in model.values():
        v.render("设备已连接")
    random.Random(args.seed).shuffle(samples)
    args.out.mkdir(parents=True, exist_ok=False)
    audio = args.out / "audio"
    audio.mkdir()
    shutil.copyfile(ref["path"],audio/"reference.wav")
    measures = []
    for i,(row, name) in enumerate(samples):
        sample = f"{i+1:02d}"
        # 每句的两个版本共享种子，减少随机韵律对比较的干扰。
        torch.manual_seed(args.seed + int(hashlib.sha256(row['key'].encode()).hexdigest()[:6],16))
        start = perf_counter()
        buf = model[name].render(row["text"], style=row["style"])
        elapsed = perf_counter() - start
        path = audio/f"{sample}.wav"
        path.write_bytes(buf)
        with wave.open(str(path)) as f:
            seconds = f.getnframes()/f.getframerate()
        measures.append(dict(sample=sample, version=name, key=row["key"], text=row["text"],
                             style=row["style"], ms=round(elapsed*1000), duration=seconds,
                             rtf=round(elapsed/seconds,4)))
        print(f"生成盲听音频 {sample}/{len(samples)}", flush=True)
    survey_id = hashlib.sha256(json.dumps(measures, sort_keys=True).encode()).hexdigest()[:12]
    with (args.out/"key.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(measures[0]))
        writer.writeheader()
        writer.writerows(measures)
    meta = dict(survey=survey_id, split=args.split, per_style=args.per_style, seed=args.seed,
                tuned=model["tuned"].metadata, reference=ref["key"], device=str(model["base"].net.device),
                prosody=model["tuned"].prosody)
    (args.out/"set.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf8")
    template = Path(__file__).with_name("listen.html").read_text(encoding="utf8")
    page = template.replace("__TOTAL__",str(len(samples))).replace("__ID__",survey_id)
    (args.out/"index.html").write_text(page,encoding="utf8")
    print("打开", args.out/"index.html")


def parse(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--base", type=Path, default=Path("models/vits-base"))
    p.add_argument("--tuned", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--per-style", type=int, default=3)
    p.add_argument("--split", choices=["val","test"],default="val")
    p.add_argument("--seed", type=int, default=42)
    return p.parse_args(argv)


if __name__ == "__main__":
    make_pack(parse())
