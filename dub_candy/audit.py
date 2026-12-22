from mix import *
import hashlib,av,shutil
f=R/'dub.mp4'
def digest(p):
 h=hashlib.sha256()
 with av.open(str(p)) as c:
  print(c.duration,c.streams.video[0],c.streams.audio[0])
  n=0
  for packet in c.demux(video=0):
   h.update(bytes(packet));n+=1
 return h.hexdigest(),n
assert digest(f)==digest(video)
with av.open(str(f)) as c:
 x=np.concatenate([a.to_ndarray() for a in c.decode(audio=0)],axis=1)
assert abs(x.shape[1]/48000-142.8)<.04
y,sr=sf.read(R/'vocals.wav')
log=json.loads((R/'log.json').read_text('utf8'))
assert len(log)==35
for j,a,b,name,begin,end,spd,text in log:
 assert a<=begin<end<=b
 sl=slice(round(48000*a),round(48000*b))
 assert np.std(y[sl])>.016 and np.corrcoef(y[sl],x[0,sl])[0,1]>.91
print('audio peak',db(abs(x).max()),'duration',x.shape[1]/48000)
q=sub.run([ff,'-hide_banner','-i',str(f),'-af','ebur128=peak=true','-f','null','-'],stderr=sub.PIPE)
print(q.stderr.decode('utf8','ignore')[-445:])
assert q.returncode==0
for s,d in [(f,dest),(R/'vocals.wav',stem)]:
 if not d.exists():shutil.copyfile(s,d)
 assert hashlib.sha256(s.read_bytes()).digest()==hashlib.sha256(d.read_bytes()).digest()
 print(d,d.stat().st_size)
