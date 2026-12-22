"""比较单句延迟及自动转写。样本少，只作运行回归。"""
import json
import re
import wave
from pathlib import Path
import numpy as np
import sherpa_onnx as sherpa
from rapidfuzz.distance import Levenshtein
from tts.measure_voice import transcription
from tts.prosody import read_wav

ROOT=Path('runs/qwen/speed')


def main():
    decode=transcription()
    cfg=sherpa.SpeakerEmbeddingExtractorConfig(model='models/voice-qa/campplus.onnx',num_threads=2)
    encoder=sherpa.SpeakerEmbeddingExtractor(cfg)
    def unit(x):
        return x/np.linalg.norm(x)
    def embed(x):
        st=encoder.create_stream()
        st.accept_waveform(16000,x)
        st.input_finished()
        return unit(np.array(encoder.compute(st)))
    refs=json.loads(Path('runs/qwen/val/lora01.json').read_text(encoding='utf8'))['refs']
    target=unit(np.mean([embed(read_wav(Path('runs/voice01/wav')/(key+'.wav'))) for key in refs],axis=0))
    for d in sorted(ROOT.iterdir()):
        if not (d/'time.jsonl').is_file():continue
        rows=[json.loads(line) for line in (d/'time.jsonl').read_text(encoding='utf8').splitlines()]
        assert len(rows)==6
        for r in rows:
            with wave.open(str(d/(str(r['i'])+'.wav'))) as w:
                x=np.frombuffer(w.readframes(w.getnframes()),'<i2').astype('float32')/32768
            # 24kHz 到 16kHz，窗函数低通后按 2:3 重采样。
            t=np.arange(-45,46)
            h=np.sinc(t/3)*np.kaiser(91,7)
            z=np.zeros(len(x)*2)
            z[::2]=x
            y=np.convolve(z,h*2/h.sum(),mode='same')[::3].astype('float32')
            hyp=re.sub('[^一-龥]','',decode(y))
            text=re.sub('[^一-龥]','',r['text'])
            r.update(hyp=hyp,errors=Levenshtein.distance(hyp,text),cosine=float(embed(y)@target))
        result={k:float(np.mean([r[k] for r in rows])) for k in ['first','cached','duration','cosine']}
        result.update(errors=sum(r['errors'] for r in rows),rtf=result['first']/result['duration'])
        print(d.name,result,flush=True)
        (d/'result.json').write_text(json.dumps(dict(summary=result,rows=rows),ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    main()
