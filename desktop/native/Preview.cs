using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.IO;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Input;
using System.Windows.Threading;
using System.Web.Script.Serialization;
using System.Net.Http;
using System.Speech.Recognition;
using System.Runtime.InteropServices;
using D=System.Collections.Generic.Dictionary<string,object>;

sealed partial class Desk {
 CheckBox preview;
 string[] titles={"声音的旅程","时域波形","频谱分析","语音识别","语音合成","课堂小结"};
 int slide=-1,limit=180;
 bool rest;
 double left=180;
 string mode="准备计时";
 Stopwatch clock=new Stopwatch();
 string PadState(){
  if(slide<0)return "课件未打开";
  return (rest?"休息中 · ":"")+"第"+(slide+1)+"页 · "+titles[slide]+(slide==1||slide==2?" · 400 Hz":"");
 }
 string TimerState(){
  int n=Math.Max(0,(int)Math.Ceiling(left-clock.Elapsed.TotalSeconds));
  if(n==0){clock.Reset();left=0;mode="时间到";}
  return mode+" · "+(n/60).ToString("00")+":"+(n%60).ToString("00");
 }
 void UpdateDemo(){
  if(preview.IsChecked!=true)return;
  devices[0].Text=controls[0].Text="预演    "+TimerState();
  devices[1].Text=controls[1].Text="预演    "+PadState();
  foreach(var t in devices.Concat(controls))t.Foreground=C("#94520A");
 }
 object DemoPad(int id){
  int to=slide;bool ok=true;string text=null;
  if(id==9||id==23){to=-1;rest=false;text="已关闭课件";}
  else if(slide<0&&(id==1||id==2||id==5||id==21||id==22)){ok=id==5;text="课件未打开";}
  else if(id==21||id==22){rest=id==21;text=rest?"休息中":"已返回课件";}
  else{
   if(id!=5)rest=false;
   if(id==0||id==3||id==20)to=0;
   if(id==4||id==8)to=5;
   if(id==6||id==7)to=id-5;
   if(id==1||id==2)to+=id==1?1:-1;
   ok=to>=0&&to<=5;
   text=ok?"第"+(to+1)+"页":to<0?"已是首页":"已是末页";
  }
  if(ok)slide=to;
  return new{ok,text,state=PadState()};
 }
 object DemoPhone(int id){
  string text=null;bool ok=true;
  left=Math.Max(0,left-clock.Elapsed.TotalSeconds);clock.Reset();
  if(id>=15&&id<=17){limit=60*(1+2*(id-15));left=limit;mode="准备计时";text="已设置计时";}
  if(id==10||id==20){mode="计时中";left=limit;text="开始计时";}
  if(id==11||id==21||id==12||id==22){
   ok=left>0;if(ok)mode=id==11||id==21?"已暂停":"计时中";text=ok?mode:"计时已结束";
  }
  if(id==13||id==23){mode="准备计时";left=limit;text="已重置";}
  if(id==18||id==19){
   double before=left;left=Math.Max(0,Math.Min(3599,left+(id==18?60:-60)));ok=before!=left;
   if(mode=="准备计时"&&left>0)limit=(int)left;
   if(mode=="时间到"&&left>0)mode="已暂停";
  }
  if(mode=="计时中")clock.Start();
  string state=TimerState();return new{ok,text=text??state,state};
 }
 async Task Simulate(int id,bool explain,Stopwatch watch=null){
  var replies=new List<object>();
  if(id<10||id>=20)replies.Add(DemoPad(id));
  if(id>=10)replies.Add(DemoPhone(id));
  UpdateDemo();
  var r=await Api("preview-feedback",new{id,replies,mode="live",explain});
  if(watch!=null)ShowReply(r);
  receipt.Text="预演    ·    "+S(r,"text");Say(receipt.Text);
  if(read.IsChecked==true&&Yes(state,"vits")){
   var wav=await Bytes("audition",new{text=S(r,"spoken"),style=S(r,"style"),live=true},watch!=null?(Action<HttpResponseMessage>)SpokenMeta:null);
   if(read.IsChecked==true)Play(wav,S(r,"spoken"),null,watch,null,watch!=null);
  }
 }

}
