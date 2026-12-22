from qa_align import *
from speech import Recognizer
def mapped(i):
    skipped={5:[0,3],8:[0],9:[38],10:[14,21,40],11:[5,21],12:[3,15,28],13:[7,8,24],14:[15,30],15:[11],17:[0],18:[8,9,19]}
    output=[]
    for j,(a,b,t) in enumerate(read(i)):
        if j in skipped.get(i,[]):continue
        if (i,j)==(13,0):
            output.extend([[.55,3.95,None],[4.29,7.32,None],[7.88,10.88,None]])
            continue
        if (i,j)==(12,24):a,t=107.32,None
        if (i,j)==(13,18):a,t=78.34,None
        if output and a<output[-1][1]:
            a=output[-1][1]=(a+output[-1][1])/2
        output.append([a,b,t])
    assert len(output)==len(txt(i)),i
    return output
def sample(x,a,b):return x[round(a*16000):round(b*16000)]
def review():
    rec=Recognizer(Path('models/base'),context=False)
    generate=rec.model.generate
    rec.model.generate=lambda *a,**kw:generate(*a,**dict(kw,max_new_tokens=60))
    checks={}
    for i in range(1,19):
        x=get_x(i)
        for k,((a,b,r),t) in enumerate(zip(mapped(i),txt(i)),1):
            y=sample(x,a,b)
            if r is None:r=trans(y)
            if sim(r,t)<100 or (i,k) in [(13,1),(13,2),(13,3),(12,23),(13,19)]:
                other=rec(y)
                tag=f'{i}.{k}'
                print(tag,t,r,other,flush=True)
                checks[tag]=[r,other]
                (work/'review.json').write_text(json.dumps(checks,ensure_ascii=False),encoding='utf8')
if __name__=='__main__':review()
