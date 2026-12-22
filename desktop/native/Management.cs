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
 TextBlock asr,tts,train,device;
 ListView history;
 TextBlock liveSummary;
 readonly double sessionStart=(DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()/1000.0);
 string Outcome(D item){
  if(!Yes(item,"ok"))return S(item,"command")==""?"未识别":"设备未完成";
  if(!item.ContainsKey("first_ms")||item["first_ms"]==null||!item.ContainsKey("interrupted"))return "无起播记录";
  if(Yes(item,"interrupted"))return "播放中断";
  if(Convert.ToInt32(item["first_ms"])<=0)return "无起播记录";
  return Convert.ToInt32(item["first_ms"])>3000?"超过 3 秒":"通过";
 }
 string TimeRow(D d){
  string src=S(d,"source")=="mic"?"语音":"手动";
  return DateTimeOffset.FromUnixTimeSeconds((long)Convert.ToDouble(d["time"])).LocalDateTime.ToString("MM-dd HH:mm:ss")+"    "+src+"    "+S(d,"command")+"    "+Outcome(d)+"    识别 "+S(d,"asr_ms","—")+" ms    起播 "+S(d,"first_ms","—")+" ms    "+S(d,"text");
 }
 void SessionTotals(List<D> items){
  int count=items.Count;
  liveSummary.Visibility=Visibility.Visible;
  if(count==0){liveSummary.Text="本次启动后尚无设备语音记录。退出预演，用 F8 发令，等播报结束后刷新。";return;}
  int ok=items.Count(d=>Outcome(d)=="通过");
  int late=items.Count(d=>d.ContainsKey("first_ms")&&Convert.ToInt32(d["first_ms"])>3000);
  int fail=items.Count(d=>Outcome(d)=="设备未完成");
  int interrupted=items.Count(d=>Yes(d,"interrupted"));
  int none=items.Count(d=>Outcome(d)=="未识别");
  int missing=items.Count(d=>Outcome(d)=="无起播记录");
  string title="本次语音";
#if LOOPBACK_TEST
  title="本机模拟";
#endif
  liveSummary.Text=title+"    "+ok+" / "+count+" 次通过    ·    超时 "+late+"    ·    设备未完成 "+fail+"    ·    未识别 "+none+"    ·    播放中断 "+interrupted+"    ·    缺起播记录 "+missing;
  liveSummary.Foreground=C(ok==count?Teal:"#98520C");
 }
 ComboBox historyType;
 string settings=Path.Combine(Data,"preferences.json");
 StackPanel ModelPage(){
  asr=T("读取中…",16,Ink,true);tts=T("读取中…",16,Ink,true);train=T("",14,Sub);device=T("",14,Sub);
  brief=new CheckBox{Content="设备播报复用已合成的常用短句",Foreground=C(Sub),Margin=new Thickness(0,0,0,12)};
  if(File.Exists(settings)){
   var prefs=json.Deserialize<D>(File.ReadAllText(settings));
   brief.IsChecked=Yes(prefs,"brief");read.IsChecked=Yes(prefs,"read");
  }
  read.Click+=SavePrefs;brief.Click+=SavePrefs;
  return V(Card(Heading("语音识别"),Space(asr),T("首页使用个人微调模型识别 24 条口令。Kuavo 页使用本地 SenseVoice，电脑助手使用 Windows 离线识别。",14,Sub)),
    ModelTest(),LoopbackEvidence(),Card(Heading("个人音色"),Space(tts),Space(device),train),
    Card(Heading("播放与服务"),brief,Space(T("默认根据设备回执实时合成。语音合成页始终重新生成音频。",13,Sub)),
     Flow(B("重连本地服务",Launch,true),Do("打开音频目录",()=>Process.Start("explorer.exe","\""+Data+"\"")))),
    T("声境 3.4    ·    Windows x64    ·    WPF",13,Sub));
 }
 void SavePrefs(object sender,RoutedEventArgs e){if(!test)File.WriteAllText(settings,json.Serialize(new{brief=brief.IsChecked,read=read.IsChecked}));}
 void ShowModels(){
  asr.Text=S(state,"model","未连接");tts.Text=S(state,"speaker","未连接");
  var m=Obj(state,"training");
  device.Text=m==null?"等待模型加载":S(m,"base")+"     ·     "+S(m,"device");
  train.Text=m==null?"":S(m,"count")+" 段个人录音    /    "+S(m,"seconds")+" 秒    /    "+S(m,"trainable")+" 个可训练参数\n训练 "+S(m,"epochs")+" 轮，选用第 "+S(m,"best")+" 轮。    验证集 "+S(m,"validation")+" 段    ·    LoRA rank "+S(m,"rank");
 }
 StackPanel HistoryPage(){
  historyType=new ComboBox{ItemsSource=new[]{"本机助手操作","设备与识别耗时","本次语音测试"},SelectedIndex=2,Width=175,Height=39,Padding=new Thickness(9,7,0,0),Margin=new Thickness(0,0,10,6)};
  liveSummary=T("",14,Ink,true);
  history=new ListView{Height=355};history.SetValue(TextBlock.LineHeightProperty,30.0);
  historyType.SelectionChanged+=delegate{Run(History);};
  return V(Card(Heading("操作明细"),Flow(historyType,B("刷新",History),B("导出设备记录 CSV",async ()=>{
     bool session=historyType.SelectedIndex==2;
     string query=session?"?mic_since="+sessionStart.ToString("F3",System.Globalization.CultureInfo.InvariantCulture):"";
     Save(await Bytes("events.csv"+query),session?"本次语音测试.csv":"设备运行记录.csv");
    })),Space(liveSummary,3,10),Space(history,0,12)),
    T("本次语音测试按设备执行成功、起播不超过 3 秒且播完计入通过。异常可能重叠。播完后刷新，实际内容须与设备屏幕核对。",13,Sub));
 }
 async Task History(){
  int index=historyType.SelectedIndex;liveSummary.Visibility=Visibility.Collapsed;
  if(index==0){
   history.ItemsSource=File.Exists(localLog)?File.ReadLines(localLog).Reverse().Take(500).Select(x=>json.Deserialize<D>(x)).Select(d=>S(d,"at")+"      "+S(d,"key")+"       "+S(d,"msg")).ToList():new List<string>{"暂无操作记录"};
  }else{
   var rows=Rows(json.DeserializeObject(Encoding.UTF8.GetString(await Bytes("history"))));
   if(historyType.SelectedIndex!=index)return;
   if(index==2){
    var session=rows.Where(d=>S(d,"source")=="mic"&&Convert.ToDouble(d["time"])>=sessionStart).ToList();
    SessionTotals(session);history.ItemsSource=session.Select(TimeRow).ToList();
   }else history.ItemsSource=rows.Take(500).Select(TimeRow).ToList();
  }
 }
 void Snap(string name){
  if(stageOn)RefreshStage();
  w.UpdateLayout();
  var bmp=new RenderTargetBitmap((int)w.ActualWidth,(int)w.ActualHeight,96,96,PixelFormats.Pbgra32);
  bmp.Render(w);var enc=new PngBitmapEncoder();enc.Frames.Add(BitmapFrame.Create(bmp));
  using(var f=File.Create(Path.Combine(Log,name+".png")))enc.Save(f);
 }
 async Task Verify(){
#if LOOPBACK_TEST
  await VerifyEndpoints();
  return;
#else
  var checks=new List<string>();Action<string> ok=s=>{checks.Add(s);File.WriteAllLines(Path.Combine(Log,"check.txt"),checks);};
  using(var g=Grammar()){ok("grammar loaded");}
  if(lines.Count==0||!cmd.SequenceEqual(Rows(collection["commands"]).Select(d=>S(d,"name"))))throw new Exception("指令或音频清单缺失");
  ok("commands 24 + 11, library "+library.Items.Count);
  for(int k=0;k<9;k++){Go(k);await Task.Delay(140);if(k!=2)Snap("page"+k);}
  ok("pairing images "+qrs.Count(q=>q.Source!=null));
  historyType.SelectedIndex=1;await History();ok("history "+history.Items.Count);
  Go(8);read.IsChecked=false;await Submit("取消置顶");await Submit("现在几点");if(!reply.Text.Contains("现在是"))throw new Exception("助手没有回应");
  Go(0);preview.IsChecked=true;
  for(int id=0;id<24;id++)await Simulate(id,false);
  await Simulate(20,false);await Simulate(1,false);await Simulate(5,true);
  if(slide!=1||!clock.IsRunning)throw new Exception("预演失败");
  ok("preview 24 + explanation");Snap("preview");
  var line0=lines.First(l=>S(l,"kind")=="asr"&&Obj(collection,"saved").ContainsKey(S(l,"key")));
  var wav=await Bytes("clip/"+S(line0,"key"));
  var check=await Api("check",wav);ok("audio "+S(check,"duration"));
  var decoded=await Api("asr?practice=1",wav);ok("asr "+S(decoded,"command"));
  if(Environment.GetCommandLineArgs().Contains("--benchmark")){
   Go(6);await Work(Benchmark);Snap("tested");ok("assessment "+string.Join(", ",rates.Select(q=>q.Text)));Go(0);preview.IsChecked=true;
  }
  if(Yes(state,"vits")){
   read.IsChecked=true;
   if(Environment.GetCommandLineArgs().Contains("--flow")){
    foreach(int idx in new[]{20,1,14,23}){
     var sample=lines.First(l=>S(l,"kind")=="asr"&&S(l,"split")=="test"&&S(l,"text")==cmd[idx]);
     var audio=await Bytes("clip/"+S(sample,"key"));
     if(!demo)throw new Exception("未进入预演");
     await Work(()=>VoiceRequest(audio,Stopwatch.StartNew()));
     for(int j=0;j<150&&firstMs<0;j++)await Task.Delay(40);
     if(firstMs<0||voiceStep.Text!=cmd[idx]||(media==null&&feedback==null))throw new Exception("预演未完成 "+cmd[idx]);
     ok("preview "+cmd[idx]+" "+firstMs+" ms "+(feedback==null?"WPF":"PCM")+" "+track);
     await Task.Delay(120);Snap("flow"+idx);StopAudio();
    }
   }
   if(!demo)throw new Exception("未进入预演");
   await Work(()=>VoiceRequest(wav,Stopwatch.StartNew()));
   for(int j=0;j<120&&firstMs<0;j++)await Task.Delay(40);
   if(firstMs<0||voiceStep.Text!=S(decoded,"command"))throw new Exception("未完成语音闭环");
   ok("preview onset "+firstMs+" ms");Snap("response");StopAudio();preview.IsChecked=false;
   Go(3);sentence.Text="今天的现场口令是蓝色风铃。";await Work(Generate);
   var bytes=generated;
   if(!proof.Text.Contains("训练集中无此整句"))throw new Exception("未收到训练集核对信息");
   ok(proof.Text);
   for(int j=0;j<60&&media!=null&&!media.NaturalDuration.HasTimeSpan;j++)await Task.Delay(100);await Task.Delay(180);Snap("playback");
   if(media==null||!media.NaturalDuration.HasTimeSpan)throw new Exception("音频播放器未就绪");
   ok("synthesis "+bytes.Length+" bytes, playback "+media.NaturalDuration.TimeSpan.TotalSeconds);StopAudio();
  }
  w.Width=960;w.Height=650;Go(0);await Task.Delay(200);Snap("small");ok("done");
#endif
 }
#if LOOPBACK_TEST
 async Task VerifyEndpoints(){
  if(!Online("pad")||!Online("phone")||demo)throw new Exception("缺少隔离终端");
  read.IsChecked=true;brief.IsChecked=false;
  var checks=new List<string>();
  foreach(int idx in new[]{16,20,1,14,21,22,23,0,6,7,3,4,2,5,8,9,15,17,10,18,19,11,12,13}){
   var line=lines.First(l=>S(l,"kind")=="asr"&&S(l,"split")=="test"&&S(l,"text")==cmd[idx]);
   byte[] audio=await Bytes("clip/"+S(line,"key"));
   firstMs=-1;
   await Work(()=>VoiceRequest(audio,Stopwatch.StartNew()));
   for(int j=0;j<140&&firstMs<0;j++)await Task.Delay(35);
   if(firstMs<0||voiceStep.Text!=cmd[idx])throw new Exception("联调失败 "+cmd[idx]);
   await Check();
   checks.Add(voiceStep.Text+"    "+firstMs+" ms    "+deviceStep.Text+"    "+track);
   File.WriteAllLines(Path.Combine(Log,"loopback.txt"),checks);
   if(idx==20||idx==1||idx==14)Snap("local"+idx);
   if(Environment.GetEnvironmentVariable("VOICE_TEST_DIR")!=null){
    for(int i=0;i<250&&(feedback!=null||media!=null);i++)await Task.Delay(40);
    if(feedback!=null||media!=null)throw new Exception("播放未完整结束");
   }
   StopAudio();await Task.Delay(80);
  }
  if(Environment.GetEnvironmentVariable("VOICE_TEST_DIR")!=null){
   await Task.Delay(400);Go(7);await History();
   if(history.Items.Count!=24)throw new Exception("运行记录未包含全部测试输入");
   await Task.Delay(120);Snap("session-history");
   File.WriteAllBytes(Path.Combine(Log,"export.csv"),await Bytes("events.csv"));
  }
 }
#endif

}

