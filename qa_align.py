from qa_transcribe import *
def read(i):
    return json.loads((work/f"rec{i:02}.json").read_text(encoding='utf8'))
def align(i,segments):
    lines=txt(i)
    @lru_cache(None)
    def dp(a,b):
        if a==len(lines) and b==len(segments):return 0,[]
        ops=[]
        for n,m in [(1,1),(1,0),(0,1),(1,2),(1,3),(2,1),(3,1),(4,1)]:
            if a+n>len(lines) or b+m>len(segments):continue
            t=''.join(lines[a:a+n])
            r=''.join(row[2] for row in segments[b:b+m])
            s=sim(t,r)
            cost=(1-s/100)*n+.14*(n+m-2) if m*n else .6 if n else .38
            score,rest=dp(a+n,b+m)
            ops.append((score+cost,[(a,b,n,m,t,r,s)]+rest))
        return min(ops,key=lambda r:r[0])
    return dp(0,0)[1]
if __name__=='__main__':
    for i in range(1,19):
        segs=read(i)
        for a,b,n,m,t,r,s in align(i,segs):
            if s==100 and m==n==1:continue
            print(f'{i}:{a+1} #{b} {n}/{m}',t,'|',r,round(s))
