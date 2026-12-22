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
 MediaPlayer media;
 Feedback feedback;
 bool voiceOrigin;
 readonly DispatcherTimer onset=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(20)};
 bool paused,changing;
 string temp,taskId;
 long firstMs;
 Stopwatch playback;
 Slider slider;
 byte[] current;
 Button play;
 string track;
 Action complete;
 void InitPlayer(){
  onset.Tick+=delegate{
   if((media==null&&feedback==null)||playback==null){onset.Stop();return;}
   // Count from microphone stop until the player reports actual playback progress, including recognition.
   if(!paused&&(feedback!=null?feedback.Seconds>0:media.Position>TimeSpan.Zero)){
    firstMs=playback.ElapsedMilliseconds;
    onset.Stop();
    if(voiceOrigin){FirstAudio(firstMs);soundStep.Text=track;}
   }
  };
  play=F<Button>("Play");slider=F<Slider>("Seek");
  slider.ValueChanged+=delegate{if(!changing&&media!=null)media.Position=TimeSpan.FromSeconds(slider.Value);};
  play.Click+=delegate{if(feedback!=null)feedback.Pause(!paused);else if(media==null)return;else if(paused)media.Play();else media.Pause();paused=!paused;play.Content=paused?"继续":"暂停";};
  F<Button>("Stop").Click+=delegate{StopAudio();};
  F<Button>("Save").Click+=async delegate{await Safe(()=>{Save(current,"声境音频.wav");return Task.CompletedTask;});};
 }
 void Save(byte[] data,string file){
  var dialog=new Microsoft.Win32.SaveFileDialog{FileName=file,Filter=file.EndsWith(".csv")?"CSV 表格|*.csv":"WAV 音频|*.wav"};
  if(dialog.ShowDialog(w)==true){File.WriteAllBytes(dialog.FileName,data);Say("文件已保存至 "+dialog.FileName);}
 }
 async void Timing(string id,long start,long total,bool interrupted){
  try{await Api("timing",new{task=id,first_ms=start,total_ms=total,voice=S(state,"speaker"),interrupted});}catch{}
 }
 void StopAudio(bool ended=false){
  if(activeStream!=null)activeStream.Cancel();
  if(media!=null||feedback!=null){
   onset.Stop();
   if(voiceOrigin&&firstMs<0){latency.Text="未检测到起播";soundStep.Text="播报中断";}
   if(feedback!=null){feedback.Dispose();feedback=null;}
   if(media!=null){media.Close();media=null;}
   if(taskId!=null&&firstMs>=0)Timing(taskId,firstMs,playback.ElapsedMilliseconds,!ended);
   if(temp!=null){try{File.Delete(temp);}catch{}temp=null;}
   Say(ended?"播放完毕":"播放已停止");
  }
  F<DockPanel>("Transport").Visibility=Visibility.Collapsed;
  var next=complete;complete=null;if(ended&&next!=null)next();
 }
 void Play(byte[] bytes,string label,string id=null,Stopwatch sw=null,Action after=null,bool voice=false){
  if(closing)return;
  StopAudio();voiceOrigin=voice;current=bytes;track=label;taskId=id;playback=sw;firstMs=-1;complete=after;
  slider.IsEnabled=true;
  if(voice){
   try{feedback=new Feedback(bytes,test);}catch(InvalidOperationException){feedback=null;}
   if(feedback!=null){
    slider.IsEnabled=false;paused=false;play.Content="暂停";F<TextBlock>("Track").Text=label;
    F<DockPanel>("Transport").Visibility=Visibility.Visible;
    onset.Start();Say("正在播报    ·    "+label);return;
   }
  }
  temp=Path.Combine(Path.GetTempPath(),"VoiceStage-"+Guid.NewGuid().ToString("N")+".wav");
  File.WriteAllBytes(temp,bytes);
  var player=media=new MediaPlayer();
  player.Volume=test?0:1;
  player.MediaOpened+=delegate{
   if(player!=media)return;
   player.Play();
   if(playback!=null)onset.Start();
  };
  player.MediaEnded+=delegate{if(media==player)StopAudio(true);};
  player.MediaFailed+=(s,e)=>{if(media==player){StopAudio();Failure(e.ErrorException);}};
  paused=false;play.Content="暂停";F<TextBlock>("Track").Text=label;
  F<DockPanel>("Transport").Visibility=Visibility.Visible;
  player.Open(new Uri(temp));
  Say("正在播放    ·    "+label);
 }
 void UpdateAudio(){
  if(rec!=null){
   double secs=rec.time.Elapsed.TotalSeconds;
   Say("正在录音    "+secs.ToString("0.0")+" 秒    ·    F8 结束    /    Esc 取消");
   if(page==0){
    voiceTitle.Text="正在录音    "+secs.ToString("0.0")+" 秒";
    meter.Value=Math.Min(15,secs);
   }
   if(secs>=14.8)Run(ToggleRecord);
  }
  if(feedback!=null){
   if(feedback.Done){StopAudio(true);return;}
   slider.Maximum=feedback.Duration;slider.Value=feedback.Seconds;
   F<TextBlock>("Elapsed").Text=slider.Value.ToString("0.0")+" / "+slider.Maximum.ToString("0.0")+" s";return;
  }
  if(media==null||!media.NaturalDuration.HasTimeSpan)return;
  changing=true;
  slider.Maximum=media.NaturalDuration.TimeSpan.TotalSeconds;slider.Value=media.Position.TotalSeconds;
  F<TextBlock>("Elapsed").Text=slider.Value.ToString("0.0")+" / "+slider.Maximum.ToString("0.0")+" s";changing=false;
 }
 async Task Speak(string msg){
  Say("正在用个人音色合成回复…");
  byte[] bytes=await Bytes("audition",new{text=msg,style="自然",live=true});
  if(read.IsChecked==true)Play(bytes,msg);
 }
 TextBox sentence;
 TextBlock counter,genInfo,proof;
 static string Header(HttpResponseMessage res,string name){
  IEnumerable<string> values;
  return res.Headers.TryGetValues(name,out values)?values.FirstOrDefault():"";
 }
 void Evidence(HttpResponseMessage res){
  var match=Header(res,"X-Training-Match");
  var same=Header(res,"X-PCM-Match");
  proof.Text="本次合成    "+Header(res,"X-Render-Ms")+" ms";
  if(match!="")proof.Text+="    ·    "+(match=="no"?"训练集中无此整句":"训练集中有该句");
  if(same!="")proof.Text+="    ·    "+(same=="no"?"与训练录音的音频数据均不同":"音频与训练录音一致");
  proof.ToolTip="生成音频编号    "+Header(res,"X-PCM-ID");
 }
 void SpokenMeta(HttpResponseMessage res){
  var ms=Header(res,"X-Render-Ms");
  if(ms!="")soundMeta.Text+="    "+ms+" ms";
  soundMeta.ToolTip=Header(res,"X-Training-Match")=="no"?"训练集中无此整句":"根据本次设备结果生成";
 }
 ComboBox tone;
 Button generate,export,replay;
 byte[] generated;
 string generatedTitle;
 System.Windows.Shapes.Path wave;
 StackPanel SynthPage(){
  sentence=new TextBox{MaxLength=36,Height=104,TextWrapping=TextWrapping.Wrap,VerticalContentAlignment=VerticalAlignment.Top,FontSize=21,Text="今天是我的现场演示，欢迎大家出题。"};
  counter=T(sentence.Text.Length+" / 36",13,Sub);
  sentence.TextChanged+=delegate{counter.Text=sentence.Text.Length+" / 36";};
  tone=new ComboBox{ItemsSource=new[]{"自然","轻快","提醒"},SelectedIndex=0,Width=112,Height=39,FontSize=15,Padding=new Thickness(10,7,0,0),Margin=new Thickness(0,0,12,6)};
  generate=B("合成并试听",()=>Work(Generate),true);
  genInfo=T("等待合成",14,Sub);proof=T("生成后可核对这句话是否出现在训练集中。",13,Teal,true);
  wave=new System.Windows.Shapes.Path{Stroke=C(Blue),StrokeThickness=1.6,Stretch=Stretch.Fill,Height=116,Margin=new Thickness(12,8,12,8)};
  replay=Do("再次试听",()=>Play(generated,generatedTitle));export=Do("另存为 WAV",()=>Save(generated,"个人音色.wav"));
  replay.IsEnabled=export.IsEnabled=false;
  return V(Card(Space(Line(T("输入新句子",17,Ink,true),counter)),Space(sentence,12),Flow(tone,generate,Do("清空",()=>sentence.Clear()),Do("查看训练信息",()=>Go(6))),
   Space(T("每次合成都用本地模型重新生成，音频会自动保存在音频库。",13,Sub),0,7)),
   Card(Heading("最新合成"),Space(genInfo),Space(proof),Space(new Border{Background=C("#F4F7FE"),Child=wave,CornerRadius=new CornerRadius(10)}),Flow(replay,export,Do("打开音频库",()=>Go(5)))));
 }
 static Geometry Waveform(byte[] wav){
  int pos=12;
  while(pos+8<wav.Length&&Encoding.ASCII.GetString(wav,pos,4)!="data"){int len=BitConverter.ToInt32(wav,pos+4);if(len<0||len>wav.Length-pos-8)return Geometry.Empty;pos+=8+len+(len&1);}
  pos+=8;
  int count=(wav.Length-pos)/2;
  var g=new StreamGeometry();
  using(var ctx=g.Open()){
   for(int x=0;x<300;x++){
    double peak=0;
    for(int n=x*count/300;n<(x+1)*count/300;n++)peak=Math.Max(peak,Math.Abs((double)BitConverter.ToInt16(wav,pos+2*n)));
    double y=Math.Max(.6,peak/400);ctx.BeginFigure(new Point(x*3,-y),false,false);ctx.LineTo(new Point(x*3,y),true,false);
   }
  }g.Freeze();return g;
 }
 async Task Generate(){
  var text=sentence.Text.Trim();if(text.Length==0){Say("请先输入一句话。",true);return;}
  string style=(string)tone.SelectedItem;
  generate.IsEnabled=false;generate.Content="正在合成…";Say("正在用个人音色生成新语音…");
  try{
   var sw=Stopwatch.StartNew();
   var wav=await Bytes("audition",new{text,style,live=true},Evidence);
   var ms=sw.ElapsedMilliseconds;
   var name=Path.Combine(Data,DateTime.Now.ToString("yyyyMMdd-HHmmss-fff"));
   if(!test){File.WriteAllBytes(name+".wav",wav);File.WriteAllText(name+".txt",style+"    "+text);}
   generated=wav;generatedTitle=text;wave.Data=Waveform(wav);
   genInfo.Text=style+"    ·    "+(ms/1000.0).ToString("0.00")+" 秒    ·    "+text;
   replay.IsEnabled=export.IsEnabled=true;Filter();Play(wav,text);
  }finally{generate.IsEnabled=true;generate.Content="合成并试听";}
 }

}
