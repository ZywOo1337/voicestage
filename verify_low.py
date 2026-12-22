"""Retest the deployed recognizer on the previous audio and fixed noise seeds, without sending actions."""
import json,time,csv,sys
from pathlib import Path
import numpy as np
from experiment import read,mix,noisy,digest
from speech import Recognizer

def waveform(x,row,i,kind,db):
    if kind=='clean':return x
    if kind=='white':return noisy(x,row,db,42)
    if kind=='lowpass':
        rng=np.random.default_rng(42000+i)
        return mix(x,db,rng,np.convolve(rng.normal(size=len(x)),np.ones(9)/9,'same').astype('float32'))
    seed=20261219 if kind.startswith('paired') else 7351121
    z=np.random.default_rng(seed+int(row['key'][1:3])*100+int(row['key'][-2:])).normal(size=len(x))
    if kind!='paired-white':z=np.convolve(z,np.ones(9)/9,'same')
    x=x.astype(float)
    y=x+z*(np.linalg.norm(x)/np.linalg.norm(z))*10**(-db/20)
    return np.rint(y/max(1,abs(y).max()/.98)*32767).astype(np.float32)/32768

def main():
    root=Path(sys.argv[1])
    adaptive='--adaptive' in sys.argv
    if adaptive:
        from speech import AdaptiveRecognizer
        from start_best import ASR,FILTERED
        root.mkdir(exist_ok=False)
        folder=Path(ASR)
    else:folder=root/'best' 
    rows=sorted(json.loads(Path('runs/strong01/test_42/inputs.json').read_text('utf8')),key=lambda r:r['key'])
    trained=set(json.loads((folder/'training_pcm.json').read_text('utf8')))
    assert len(rows)==48 and all(r['split']=='test' and r['pcm'] not in trained and digest(Path(r['file']))==r['sha256'] for r in rows)
    if adaptive:
        alternate=set(json.loads((Path(FILTERED)/'training_pcm.json').read_text('utf8')))
        assert trained==alternate
        m=AdaptiveRecognizer(ASR,FILTERED)
        print(m.low.model.device,flush=True)
    else:
        m=Recognizer(folder)
        print(m.model.device,flush=True)
    tests=[('clean',None)]+[(k,d) for k in ['white','lowpass'] for d in [5,0,-3,-6]]+[(k,d) for k in ['paired-low','paired-white'] for d in [0,-3,-6]]+[('new-low',-6)]
    report={'sha256':digest(folder/'model.safetensors'),'n':len(rows),'results':[]}
    if adaptive:report['filtered_sha256']=digest(Path(FILTERED)/'model.safetensors')
    with (root/'check.csv').open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow('key kind snr expected raw command elapsed_ms branch'.split())
        for kind,db in tests:
            correct=wrong=0
            for i,r in enumerate(rows):
                x=waveform(read(Path(r['file'])),r,i,kind,db)
                t=time.perf_counter();a=m.recognize(x);ms=round(1000*(time.perf_counter()-t))
                w.writerow([r['key'],kind,db,r['text'],a['text'],a['command'],ms,a.get('branch','single')])
                correct+=int(a['text']==r['text'])
                wrong+=int(a['command']!='' and a['command']!=r['text'])
            report['results'].append(dict(kind=kind,snr=db,hits=correct,wrong=wrong))
            print(kind,db,correct,wrong,flush=True);f.flush()
            (root/'check.json').write_text(json.dumps(report,indent=2),'utf8')

if __name__=='__main__':main()
