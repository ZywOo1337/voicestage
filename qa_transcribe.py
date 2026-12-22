from qa_scan import *
from functools import lru_cache
from pypinyin import lazy_pinyin
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein
import re
import time

order=[None,1,3,4,5,6,7,8,9,10,0,11,12,2,13,14,15,16,17]
def scanlog():
    return json.loads((work/"scan.json").read_text(encoding="utf8"))
@lru_cache(maxsize=1)
def recognizer():
    import sherpa_onnx as s
    for f in list(Path('models/qa-asr').glob('*.onnx'))+list(Path('models').glob('sherpa*/model.int8.onnx')):
        if f.stat().st_size==239233841 and hashlib.sha256(f.read_bytes()).hexdigest()=='c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51':
            return s.OfflineRecognizer.from_sense_voice(model=str(f),tokens=str(f.parent/'tokens.txt'),language='zh',use_itn=False,num_threads=3)
    raise FileNotFoundError('model')
def trans(x):
    rec=recognizer()
    stream=rec.create_stream()
    stream.accept_waveform(16000,x)
    rec.decode_stream(stream)
    return stream.result.text.strip()
def get_x(i):return load(order[i])
def txt(i):return [row['text'] for row in PARTS[i]['lines']]
@lru_cache(None)
def py(text):
    return lazy_pinyin(re.sub('[^一-龥]','',text))
def sim(a,b):return round(fuzz.ratio(py(a),py(b)),1)
def initial(i):
    m=scanlog()[order[i]]
    x=get_x(i)
    iscmd=PARTS[i]['lines'][0]['kind']=='asr'
    gap=.36 if iscmd else .94
    th=m['threshold']+3
    return cuts(x,th,gap,.18,.2,12)
def run(i):
    x=get_x(i)
    segments=initial(i)
    results=[]
    for a,b in segments:
        phrase=trans(x[round(a*16000):round(b*16000)])
        results.append([a,b,phrase])
    (work/f"rec{i:02}.json").write_text(json.dumps(results,ensure_ascii=False),encoding='utf8')
    print(i,len(results),results[0],flush=True)
if __name__=='__main__':
    for _ in range(50):
        try:recognizer();break
        except FileNotFoundError:time.sleep(3)
    for i in [1,9,2,3,4,5,6,7,8,16,17,10,11,12,13,14,15,18]:
        run(i)
