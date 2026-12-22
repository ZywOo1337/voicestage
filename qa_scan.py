import json,hashlib,sys
from pathlib import Path
import av
import numpy as np
from phone import read_audio, PARTS
work=Path("data/qa")
def load(i):
    return np.load(work/f"{i:02}.npy")
def levels(x):
    return 10*np.log10(1e-10+(x[:len(x)//160*160].reshape(-1,160)**2).mean(axis=1))
def cuts(x,th,gap,pre=.11,post=.13,min_voice=10):
    ids=np.flatnonzero(levels(x)>th)
    if not len(ids):return []
    spans=[a for a in np.split(ids,np.flatnonzero(np.diff(ids)>6)+1) if len(a)>=4]
    if not spans:return []
    ids=np.concatenate(spans)
    segs=np.split(ids,np.flatnonzero(np.diff(ids)>round(100*gap))+1)
    return [[max(0.,round(s[0]/100-pre,3)),min(len(x)/16000,round((s[-1]+1)/100+post,3))] for s in segs if len(s)>=min_voice]
def scan():
    work.mkdir(parents=True,exist_ok=True)
    if (work/"scan.json").exists():
        raise FileExistsError("已保存本批录音的索引。请为新录音另选工作目录。")
    stats=[]
    for i,p in enumerate(sorted(Path("data/手机录音").glob("*.m4a"),key=lambda p:int(p.stem.split()[-1]) if len(p.stem.split())>1 and p.stem.split()[-1].isnumeric() else 0)):
        raw=p.read_bytes()
        x=read_audio(raw)
        with av.open(str(p)) as src:
            s=src.streams.audio[0]; ch=s.channels; hz=s.sample_rate
            samples=np.concatenate([f.to_ndarray() for f in src.decode(audio=0)],axis=1)
            sat=float((abs(samples)>=.999).mean())
            origpeak=float(abs(samples).max())
            del samples
        v=levels(x)
        l,m,h=np.percentile(v,[10,50,90])
        peak=float(np.max(abs(x)))
        th=round(max(l+10,h-25,-53),1)
        nums=[len(cuts(x,th,g)) for g in [.18,.24,.3,.36,.42,.5,.6,.7,.9,1.1,1.4]]
        np.save(work/f"{i:02}",x)
        item=dict(id=i,name=p.name,sha=hashlib.sha256(raw).hexdigest(),duration=len(x)/16000,hz=hz,ch=ch,origpeak=origpeak,rawsat=sat,peakdb=float(20*np.log10(peak)),low=l,mid=m,high=h,threshold=th,counts=nums)
        stats.append(item)
        print(i,p.stem[-4:],round(len(x)/16000,1),round(20*np.log10(peak),1),round(100*sat,4),round(l),round(m),round(h),th,nums,flush=True)
    (work/"scan.json").write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=="__main__":scan()
