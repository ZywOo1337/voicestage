"""仅用合成信号的临时联调。检查点、音频、模拟盲评分数均不会写入正式目录。"""
import csv
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import wave
from io import BytesIO

import numpy as np
import torch

from catalog import prompts
from tts.listen import make_pack, parse as listen_args
from tts.score import summarize
from tts.train import monotonic_path, train, parse as train_args
from vits_voice import Voice, STYLES, ids_for


def check_paths():
    rng = np.random.default_rng(42)
    for frames in range(3, 9):
        for k in range(1, frames+1):
            s = rng.normal(size=(frames, k)).astype("float32")
            q = monotonic_path(s)
            score = s[np.arange(frames),q].sum()
            reference = max(s[np.arange(frames),np.cumsum([int(i in cuts) for i in range(frames)])].sum()
                            for cuts in combinations(range(1,frames),k-1))
            assert np.isclose(score,reference), (score, reference)


def check_pipeline(folder, base, test_browser=False):
    torch.manual_seed(42)
    root=folder/"set"
    wav=root/"wav"
    wav.mkdir(parents=True)
    voice=Voice(base)
    assert not voice.tuned
    for r in prompts():
        if r["kind"]=="tts":
            ids_for(voice.tok,r["text"])
    texts=(("设备连接成功","现在翻到第三页","手机已暂停"),("现在开始计时","欢迎大家","平板暂时离线"))
    for split, script in zip(("train","val"),texts):
        with (root/f"{split}.jsonl").open("w",encoding="utf8") as f:
            for i,style in enumerate(STYLES):
                key=split+str(i)
                clip=voice.render(script[i],style)
                (wav/f"{key}.wav").write_bytes(clip)
                print(json.dumps(dict(kind="tts",style=style,key=key,text=script[i],split=split),ensure_ascii=False),file=f)
    out=folder/"trial"
    train(train_args(["--data",str(root),"--base",str(base),"--out",str(out),
                      "--epochs","1","--device","cpu"]))
    tuned=out/"best"
    trained=Voice(base,tuned)
    assert trained.tuned
    assert not torch.equal(voice.net.decoder.cond.weight.cpu(),trained.net.decoder.cond.weight.cpu())
    assert not torch.equal(trained.net.embed_speaker.weight[0],trained.net.embed_speaker.weight[1])
    with wave.open(BytesIO(trained.render("手机剩余3分50秒"))) as f:
        assert f.getframerate()==16000 and f.getnframes()>5000
    kit=folder/"listen"
    make_pack(listen_args(["--data",str(root),"--base",str(base),"--tuned",str(tuned),
                           "--out",str(kit),"--split","val","--per-style","1"]))
    rating=folder/"simulated.json"
    if test_browser:
        check_browser(kit,rating)
    else:
        key=json.loads((kit/"set.json").read_text(encoding="utf8"))
        with (kit/"key.csv").open(encoding="utf-8-sig") as f:
            entries=[dict(sample=row["sample"],natural="3",similar="4",style="自然") for row in csv.DictReader(f)]
        rating.write_text(json.dumps(dict(survey=key["survey"],entries=entries)),encoding="utf8")
    score=summarize(kit,[rating])
    assert len(score)==2 and all(r["clips"]==3 and r["naturalness"]==3 for r in score)
    assert all(np.isclose(r["style_accuracy"],.3333) for r in score)
    print("PASS: VITS 训练、验证、权重重载、试听包和模拟评分。未使用个人录音。")


def check_browser(kit,rating):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b=p.chromium.launch(channel="msedge",args=["--mute-audio"])
        page=b.new_page()
        page.goto((kit/"index.html").as_uri())
        for sel in ["ref","clip"]:
            page.locator("#"+sel).evaluate("a=>{a.muted=true;a.playbackRate=4}")
        page.locator("#ref").evaluate("a=>a.play()")
        page.wait_for_function("document.getElementById('ref').ended")
        for i in range(6):
            page.locator("#clip").evaluate("a=>{a.muted=true;a.playbackRate=4;return a.play()}")
            page.wait_for_function("document.getElementById('clip').ended")
            page.locator("#natural input").nth(2).check()
            page.locator("#similar input").nth(3).check()
            page.locator("#style input").first.check()
            if i==5:
                with page.expect_download() as ticket:
                    page.click("#next")
                ticket.value.save_as(rating)
            else:
                page.click("#next")
        b.close()


if __name__=="__main__":
    import sys
    check_paths()
    with TemporaryDirectory() as directory:
        check_pipeline(Path(directory),Path("models/vits-base"),"--browser" in sys.argv)
