"""在项目根目录运行，比较预训练权重和新版主控实际选用的微调权重。"""
import json
from pathlib import Path
import numpy as np
from safetensors import safe_open
from start_best import ASR, TTS


def compare(base, tuned, allowed, anchor=None):
    rows = []
    with safe_open(base, framework="np") as src, safe_open(tuned, framework="np") as dst:
        expected = set(src.keys()) if anchor is None else allowed
        if set(dst.keys()) != expected:
            raise ValueError(f"权重清单不匹配 {tuned}")
        for key in dst.keys():
            a, b = src.get_tensor(key), dst.get_tensor(key)
            if key == "embed_speaker.weight":
                # 训练从同一说话人的向量开始，复制初始化本身不算学习。
                if not np.array_equal(a[3:], b[3:]):
                    raise ValueError("未使用的说话人行发生变化")
                a, b = np.repeat(a[[anchor]], 3, axis=0), b[:3]
            if a.shape != b.shape or not np.isfinite(b).all():
                raise ValueError(key)
            n = int(np.count_nonzero(a != b))
            if n and key not in allowed:
                raise ValueError(f"冻结参数发生变化 {key}")
            if key in allowed:
                rows.append(dict(name=key, size=int(b.size), changed=n))
    return dict(base=str(base), tuned=str(tuned), compared=sum(r["size"] for r in rows),
                changed=sum(r["changed"] for r in rows), tensors=rows)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


if __name__ == "__main__":
    asr = Path(ASR)
    tts = Path(TTS)
    meta = read(tts/"adapter.json")
    report = {
        "Whisper": compare("models/base/model.safetensors", asr/"model.safetensors",
                           set(read(asr.parent/"run.json")["updated"])),
        "VITS": compare("models/vits-base/model.safetensors", tts/"adapter.safetensors",
                        set(read("runs/gpu02_tts/run.json")["trained"]), meta["anchor"])
    }
    for name, item in report.items():
        print(name, item["changed"], "/", item["compared"], "个数值有变化")
    Path("runs/transfer_check.json").write_text(json.dumps(report, indent=2), encoding="utf8")
