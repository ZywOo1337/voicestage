"""Replay the held-out recordings against the active local model. Never dispatch a command."""
import csv
import io
import json
import os
from pathlib import Path
import sys
import threading
import urllib.request
import wave

from catalog import COMMANDS
from experiment import digest, noisy, read

ROOT = Path(__file__).resolve().parent
INPUTS = ROOT / "runs/strong01/test_42/inputs.json"
OUT = ROOT / "runs/native"
URL = "http://127.0.0.1:8768/api/"
http = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def emit(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def sample(x, line, db, kind="white"):
    if db is None:
        return (ROOT / line["file"]).read_bytes()
    if kind=="low":
        from verify_low import waveform
        y=waveform(x,line,0,"paired-low",db)
        pcm=(y*32768).round().astype("<i2")
    else:
        pcm=(noisy(x,line,db,seed=42)*32767).round().astype("<i2")
    with io.BytesIO() as stream:
        with wave.open(stream, "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", ""))
            f.writeframes(pcm.tobytes())
        return stream.getvalue()


def main():
    stop = threading.Event()
    def watch():
        sys.stdin.readline()
        stop.set()
    if "--desktop" in sys.argv:
        threading.Thread(target=watch, daemon=True).start()
    items = json.loads(INPUTS.read_text(encoding="utf-8"))
    assert len(items) == 48 and {c["name"] for c in COMMANDS} == {r["text"] for r in items}
    for r in items:
        if r["split"] != "test" or digest(ROOT / r["file"]) != r["sha256"]:
            raise ValueError("测试录音已变更，请核对 " + r["key"])
    results = []
    groups = []
    model = None
    for kind,db in (("clean",None),("white",5),("white",0),("low",0),("low",-3),("low",-6)):
        hits = 0
        for j, r in enumerate(items, 1):
            if stop.is_set():
                return
            buf = sample(read(ROOT / r["file"]), r, db,kind)
            with http.open(URL + "asr?practice=1", data=buf, timeout=12) as response:
                res = json.load(response)
            if model is None:
                model = res["model"]
            if res["model"] != model:
                raise ValueError("测试中途识别模型改变，请重测。")
            match = res["text"] == r["text"]
            hits += int(match)
            results.append([r["key"], "clean" if db is None else db, r["text"], res["text"],
                            int(match), res["asr_ms"], model, 20261219 if kind=="low" else 42,kind])
            emit(group=len(groups), n=j, hits=hits, count=len(results))
        groups.append(hits)
    OUT.mkdir(exist_ok=True, parents=True)
    tmp = OUT / ("benchmark-%d.tmp" % os.getpid())
    with tmp.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["录音编号", "SNR (dB)", "口令", "实际转写", "精确匹配", "识别毫秒", "模型", "随机种子", "噪声类型"])
        writer.writerows(results)
    tmp.replace(OUT / "benchmark25.csv")
    emit(done=True, hits=groups, model=model)


if __name__ == "__main__":
    try:
        main()
    except Exception as err:
        emit(error=str(err) or "测试清单不完整")
        sys.exit(1)
