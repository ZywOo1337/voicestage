from voice import *
import numpy as np,subprocess as sub,os
from scipy.signal import butter,sosfiltfilt,resample_poly
from scipy.ndimage import maximum_filter1d,gaussian_filter1d
ff=str(next((R/'lib').rglob('ffmpeg*.exe')))
dest=base/'积木小队·糖果星球-本人音色配音版.mp4'
stem=base/'积木小队·糖果星球-本人音色旁白.wav'
def cmd(*args,**kwargs):return sub.run([ff,'-v','error','-nostdin','-y',*map(str,args)],check=True,**kwargs)
def tempo(x,s):
 if abs(s-1)<.004:return x
 return np.frombuffer(cmd('-f','f32le','-ar',24000,'-ac',1,'-i','-','-af',f'atempo={s}','-f','f32le','-',input=x.astype('f').tobytes(),stdout=sub.PIPE).stdout,dtype=np.float32).copy()
def db(x):return 20*np.log10(np.maximum(x,1e-8))
def run():
 choices={1:'c',4:'b',7:'c',12:'c',13:'',18:'b',19:'b',24:'b',27:'b',28:'b',29:'c',30:'b'}
 out=np.zeros(round(142.8*24000))
 log=[]
 for j,a,b,t,style in lines():
  src=R/f'v{j:02d}{choices.get(j,"")}.wav'
  y,sr=sf.read(src)
  assert sr==24000
  y=sosfiltfilt(butter(2,72,'highpass',fs=sr,output='sos'),y)
  rms=np.mean(y[:len(y)//240*240].reshape(-1,240)**2,axis=1)**.5
  act=np.flatnonzero(rms>max(.0017,rms.max()*.012))
  y=y[max(0,(act[0]-5)*240):min(len(y),(act[-1]+9)*240)]
  speed=max(.919,min(1.,(act[-1]-act[0])*.01/(b-a-.4)),len(y)/sr/(b-a-.15))
  if j in (1,13,17,29,30):speed=max(.90,len(y)/sr/(b-a-.16))
  y=tempo(y,speed)
  if len(y)/sr>b-a-.08:y=tempo(y,len(y)/sr/(b-a-.12))
  y[:360]*=np.linspace(0,1,360)
  y[-600:]*=np.linspace(1,0,600)
  # Match energy across sentences using voiced frames after frequency weighting.
  z=sosfiltfilt(butter(2,130,'highpass',fs=sr,output='sos'),y)
  z+=.5*sosfiltfilt(butter(1,1700,'highpass',fs=sr,output='sos'),y)
  e=np.mean(z[:len(z)//1200*1200].reshape(-1,1200)**2,axis=1)
  level=np.sqrt(e[e>np.max(e)*.012].mean())
  y*=.101/level
  pk=maximum_filter1d(abs(y),size=1211)
  y/=gaussian_filter1d(np.maximum(1,pk/.75),sigma=165)
  slack=b-a-len(y)/sr
  begin=a+min(.24,max(.045,slack*.32))
  if j==1:begin=.25
  i=round(begin*sr);end=(i+len(y))/sr
  assert end<=b and begin>=a,(j,begin,end,a,b)
  out[i:i+len(y)]=y
  log.append([j,a,b,src.name,round(begin,3),round(end,3),round(speed,3),t])
 (R/'log.json').write_text(json.dumps(log,ensure_ascii=False,indent=1),encoding='utf8')
 voice=resample_poly(out,2,1)
 sf.write(R/'vocals.wav',voice,48000,subtype='PCM_24')
 x,rate=sf.read(R/'original.wav')
 x=np.pad(x,((0,len(voice)-len(x)),(0,0)))
 x=sosfiltfilt(butter(2,180,'highpass',fs=rate,output='sos'),x,axis=0)
 lev=np.sqrt((x.reshape(-1,480,2)**2).mean((1,2)))
 gate=gaussian_filter1d(np.clip(maximum_filter1d(lev,9)/.012,0.04,1.),1.35)
 x*=np.repeat(gate,480)[:,None]*.32
 mixed=voice[:,None]+x
 print('mix peak',db(np.max(abs(mixed))),'voice peak',db(np.max(abs(voice))))
 sf.write(R/'mix.wav',mixed,rate,subtype='PCM_24')
 cmd('-i',video,'-i',R/'mix.wav','-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','256k','-metadata:s:a:0','language=zho','-metadata:s:a:0','title=中文讲解','-movflags','+faststart',R/'dub.mp4')
if __name__=='__main__':run()
