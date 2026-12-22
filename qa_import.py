"""本批录音的核对结果，仅适用于 data/qa/scan.json 所指的原件。"""
from qa_review import mapped,sample,get_x,scanlog,order,PARTS,work
from pathlib import Path
from phone import pack,read_audio
import json,hashlib,csv,sys
import numpy as np
from records import save_clip,inspect_audio,decode

fingerprints="ced500f77f20 b37ad613b8ae 2515922a5d6d 86ae2c228954 0e369aee7e1d d95b70b6606c 90c66d9baf29 96905e44bf66 8b464bc14141 ae687dc9eae1 6a451603cd57 f6690103517a 8f4d31cc752d c25552dd92aa f04e75973ca4 f52bc5890369 d4b5a6ed6a08 7f38d17d59bd".split()
trim={(1,20):(.27,.08),(3,23):(0,.08),(5,14):(.04,0),(5,23):(.08,0),(13,1):(.58,0),(13,3):(.47,0),(13,7):(.22,0),(15,6):(.10,0)}
revisions={
(9,16):('问答','回答'),(9,19):('到这里就','就到这里'),(9,26):('也可能','可能也'),
(10,5):('还剩','还剩下'),(10,35):('听得见','能听见'),
(11,29):('中间那行','中间的行'),(11,34):('先把','请先把'),
(12,3):('一楼的','一楼'),(12,5):('旁边可以','旁边还可以'),(12,11):('旁边那个黑色的','旁边的那个黑色'),(12,18):('一份','份'),
(13,6):('要不要再试一种办法','要不再试一种方法'),(13,8):('黑板前面','黑板面前'),(13,10):('新到的','新到'),(13,20):('找着','找到'),(13,24):('一道','道'),(13,26):('总算','总算是'),(13,38):('赶上','赶上了'),
(14,4):('看不清可以','看不清的可以'),(14,21):('阳台上','阳台上面'),(14,24):('冰箱里','冰箱里的'),
(15,6):('办法','方法'),(15,14):('骑车时','骑车的时候'),(18,6):('找到了','找到')}
hold={(10,29):'漏掉的读音待核',(10,33):'再猜处疑似重复',(13,2):'空着前有卡顿',(13,7):'开头有持续杂音',(13,12):'音乐会处不清楚',(13,27):'这条处不清楚',(13,39):'山顶处不清楚',(14,18):'续借疑似读反'}
def prepare():
    scan=scanlog()
    assert [s['sha'][:12] for s in scan]==fingerprints
    result=[]
    for i in range(1,19):
        m=scan[order[i]]
        raw=(Path("data/手机录音")/m['name']).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==m['sha']
        x=read_audio(raw)
        assert np.array_equal(x,get_x(i))
        end=0
        for k,((a,b,r),line) in enumerate(zip(mapped(i),PARTS[i]['lines'],strict=True),1):
            tag=i,k
            u,v=trim.get(tag,(0,0))
            a,b=round(float(a+u),5),round(float(b-v),5)
            assert end<=a<b<=len(x)/16000+.00001
            end=b
            row=dict(line,source='phone',source_sha256=m['sha'],part=f'{i:02}',sentence=k,start_sec=a,end_sec=b)
            if tag in revisions:
                old,new=revisions[tag]
                assert row['text'].count(old)==1
                row['spoken_text']=row['text'].replace(old,new)
            if tag in hold:row['qa_hold']=hold[tag]
            buf=pack(sample(x,a,b))
            stats=inspect_audio(decode(buf),dict(row,text=row.get('spoken_text',row['text'])))
            assert not stats['fail'],(tag,stats)
            path=Path("data/wav")/(row['key']+'.wav')
            if path.exists() and buf!=path.read_bytes():raise ValueError(str(path))
            result.append((row,buf,stats))
    assert len(result)==len({hashlib.sha256(buf).digest() for row,buf,s in result})==510
    return result
if __name__=='__main__':
    items=prepare()
    for row,buf,s in items:
        if s['notes']:print(row['part'],row['sentence'],s['notes'])
        if '--save' in sys.argv:
            save_clip(Path("data"),row,buf,False)
    print('共',len(items),'实读调整',len(revisions),'暂缓',len(hold))

