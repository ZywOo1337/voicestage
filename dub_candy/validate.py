from voice import *
import numpy as np
import sherpa_onnx as sh
from scipy.signal import resample_poly
from pypinyin import lazy_pinyin
rec=sh.OfflineRecognizer.from_sense_voice(model='models/qa-asr/model.int8.onnx',tokens='models/qa-asr/tokens.txt',language='zh',use_itn=False,num_threads=4)
def trans(x,sr):
 s=rec.create_stream()
 s.accept_waveform(16000,np.pad(resample_poly(x,16000,sr),2400).astype('float32'))
 rec.decode_stream(s)
 return s.result.text.strip()
def py(t):return ''.join(lazy_pinyin(re.sub('[^一-龥a-zA-Z]','',t).lower()))
def validate():
 for i,a,b,t,style in lines():
  f=R/f'v{i:02d}.wav'
  for _ in range(100):
   if f.exists():break
   time.sleep(.5)
  for path in sorted(R.glob(f'v{i:02d}*.wav')):
   if path.with_suffix('.txt').exists():continue
   x,sr=sf.read(path)
   y=trans(x,sr)
   path.with_suffix('.txt').write_text(y,encoding='utf8')
   print(path.stem,round(len(x)/sr,2),round(b-a,2),y, 'ok' if py(y)==py(t) else t,flush=True)
if __name__=='__main__':validate()
