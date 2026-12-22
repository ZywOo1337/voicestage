from pathlib import Path
import re,requests,io,time,sys,soundfile as sf,json
R=Path(__file__).resolve().parent
base=Path("E:/OBS录制")
video=base/"积木小队·糖果星球-讲解字幕版.mp4"
srt=base/"积木小队·糖果星球-讲解字幕.srt"
def timecode(s):
 a,b,c,d=map(int,re.split("[:,]",s));return a*3600+b*60+c+d/1000
def lines():
 for block in re.split('\n\n+',srt.read_text("utf-8-sig").strip()):
  idx,ts,orig=block.split('\n');j=int(idx);s,e=map(timecode,ts.split(" --> "))
  text=orig.replace(" · ","，").replace("「","“").replace("」","”").replace("12","十二").translate(str.maketrans("12345","一二三四五")).replace(' ','')
  text=text.replace("选重复三次","选“重复三次”").replace('把前进一格','把“前进一格”').replace('告诉AI助手星宝队长','告诉AI助手，星宝队长').replace('还朝着','还朝着')
  if text[-1] not in "。？！":text+=('！' if j in (1,6,16,17,31,34) else '。')
  style="轻快" if j in (1,3,4,6,7,16,17,18,19,20,21,24,27,29,31,33,34,35) else "自然"
  yield j,s,e,text,style
def synth(i,text,style,suffix=""):
 f=R/f'v{i:02d}{suffix}.wav'
 if f.exists():return
 for _ in range(5):
  r=session.post("http://127.0.0.1:8768/api/audition",json=dict(text=text,style=style,live=True),timeout=90)
  if r.status_code!=409:break
  time.sleep(1)
 if r.status_code!=200:raise ValueError((i,r.status_code,r.text[:180]))
 info=sf.info(io.BytesIO(r.content))
 print(i,style,text,info.duration,flush=True)
 f.write_bytes(r.content)
session=requests.Session();session.trust_env=False
if __name__=='__main__':
 for j,s,e,t,style in lines():
  synth(j,t,style)
