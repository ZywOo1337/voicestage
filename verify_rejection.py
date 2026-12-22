"""Apply the personal recognizer to non-command speech and background only. No controller."""
import csv
import json
from pathlib import Path
import numpy as np
from experiment import read,digest
from speech import AdaptiveRecognizer
import start_best

def main():
    model=Path(start_best.ASR)
    rows=[json.loads(x) for x in Path("data/clips.jsonl").read_text("utf8").splitlines() if x.strip()]
    clips=[r for r in rows if r["kind"]=="tts" and r["split"]=="test"]
    assert len(clips)==18
    engine=AdaptiveRecognizer(model,start_best.FILTERED,cpu_only=True)
    samples=[]
    for r in clips:
        p=Path('data/wav')/(r['key']+'.wav')
        assert digest(p)==r['sha256']
        samples.append(('reading',r['key'],read(p)))
    rng=np.random.default_rng(12053)
    for i in range(18):
        n=rng.normal(size=23040)
        y=np.convolve(n,np.ones(i+1),'same')/np.sqrt(i+1)
        samples.append(('noise',str(i),np.asarray(.04*y,dtype=np.float32)))
    with (Path('runs/adaptive01/reject_guarded.csv')).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['source','key','raw','command'])
        for category,key,y in samples:
            v=engine.recognize(y)
            w.writerow([category,key,v["text"],v["command"]])
            f.flush()
    print('noncommand checks',len(samples))

if __name__=='__main__':main()
