"""Independently check the input filter against the complete saved signal matrix."""
import json
from pathlib import Path
import numpy as np
from experiment import read
from verify_low import waveform
from speech import varying_spectrum
import native_benchmark as bench
from records import decode

def check():
    root=Path("runs/adaptive01")
    rows=sorted(json.loads(bench.INPUTS.read_text('utf8')),key=lambda r:r['key'])
    runs=json.loads((root/'check.json').read_text('utf8'))['results']
    assert len(rows)==48 and len(runs)==16
    rejected=[]
    for i,r in enumerate(rows):
        x=read(Path(r['file']))
        for case in runs:
            k,d=case['kind'],case['snr']
            if not varying_spectrum(waveform(x,r,i,k,d)):rejected.append([r['key'],k,d])
        for k,d in (('clean',None),('white',5),('white',0),('low',0),('low',-3),('low',-6)):
            if not varying_spectrum(decode(bench.sample(x,r,d,k))):rejected.append([r['key'],'wav-'+k,d])
    # New noise seeds, lengths and low-pass widths. No speech in these clips.
    rng=np.random.default_rng(831014)
    passed=0
    for _ in range(600):
        size=int(rng.integers(8000,48000))
        width=int(rng.integers(1,28))
        bg=np.convolve(rng.normal(size=size),np.ones(width),'same')/np.sqrt(width)
        passed+=int(varying_spectrum(np.asarray(.04*bg,dtype=np.float32)))
    report=dict(command_inputs=len(rows)*len(runs),desktop_inputs=len(rows)*6,
        rejected=rejected,noise=600,noise_gate_pass=passed)
    (root/'gate_check.json').write_text(json.dumps(report,indent=2),'utf8')
    print(report)
if __name__=='__main__':check()
