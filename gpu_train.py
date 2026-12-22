"""CUDA-only local training. Use separate output folders for each experiment."""
import argparse
import gc
import json
import os
from pathlib import Path
import sys
import time

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--name", default=time.strftime("gpu_%Y%m%d_%H%M%S"))
    p.add_argument("--stage", choices=["all","asr","tts","listen"],default="all")
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--epochs", type=int, default=5)
    args = p.parse_args()
    if not args.name.isascii() or not args.name.replace("_","").isalnum() or args.epochs < 1:
        p.error("请用字母、数字和下划线命名，并指定正整数训练轮数")
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("未检测到 CUDA，已停止，未改用 CPU。请使用 GPU 环境运行。")
    torch.set_num_threads(4)
    device = torch.cuda.current_device()
    probe = torch.randn((128,128),device="cuda",requires_grad=True)
    (probe @ probe).square().mean().backward()
    assert probe.grad.is_cuda and torch.isfinite(probe.grad).all()
    del probe
    meta = dict(gpu=torch.cuda.get_device_name(device),cuda=torch.version.cuda,
                torch=str(torch.__version__),python=sys.version.split()[0])
    print(meta,flush=True)
    paths = {k:Path("runs")/(args.name+"_"+k) for k in ("asr","tts","listen")}
    stages = list(paths) if args.stage=="all" else [args.stage]
    for key in stages:
        if paths[key].exists():
            raise FileExistsError(paths[key])
    for key in stages:
        gc.collect()
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        start = time.perf_counter()
        out = paths[key]
        print(time.strftime("%H:%M:%S"),key,out,flush=True)
        if key == "asr":
            import experiment
            sys.argv=["experiment.py","suite","--epochs","5","--out",str(out)]
            experiment.main()
        elif key == "tts":
            from tts.train import train, parse
            train(parse(["--device","cuda","--epochs",str(args.epochs),"--data",str(args.data),"--out",str(out)]))
        else:
            from tts.listen import make_pack, parse
            make_pack(parse(["--tuned",str(paths["tts"]/"best"),"--out",str(out),
                             "--split","val","--per-style","2","--data",str(args.data)]))
        torch.cuda.synchronize()
        report = dict(meta,elapsed_sec=round(time.perf_counter()-start,2),
                      peak_MiB=round(torch.cuda.max_memory_allocated()/2**20,1))
        if key!="listen":
            logs = [out / v / "run.json" for v in ("v1","v2")] if key=="asr" else [out/"run.json"]
            for log in logs:
                assert json.loads(log.read_text(encoding="utf8"))["device"].startswith("cuda")
        (out/"gpu.json").write_text(json.dumps(report,indent=2),encoding="utf8")
        print(report,flush=True)


if __name__=="__main__":
    main()
