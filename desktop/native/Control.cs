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
 string[] cmd="打开课件 下一页 上一页 回到首页 跳到末页 查询页码 展示波形 展示频谱 显示总结 关闭课件 开始计时 暂停计时 继续计时 重置计时 查询剩余时间 设为一分钟 设为三分钟 设为五分钟 增加一分钟 减少一分钟 开始展示 中场休息 恢复展示 结束展示".Split();
 string[] pc="打开记事本 打开计算器 打开课程报告 窗口置顶 取消置顶 最大化窗口 还原窗口 现在几点".Split();
 string[] scenes="准备一分钟演讲 准备三分钟演讲 准备五分钟演讲".Split();
 TextBlock[] devices=new TextBlock[2],controls=new TextBlock[2];
 TextBlock reply,receipt,local,speaking;
 TextBox input;
 CheckBox read,brief;
 Button listen,record;
 SpeechRecognitionEngine mic;
 StackPanel recent;
 string localLog=Path.Combine(Data,"activity.jsonl");
 Border Device(string title,string icon,TextBlock status){
  var sym=T(icon,22,Blue);sym.FontFamily=new FontFamily("Segoe MDL2 Assets");
  return Card(Space(Line(T(title,15,Ink,true),sym),10),status);
 }
 StackPanel Home(){
  local=T("可以控制",14,Teal);
  input=new TextBox{Height=45,MaxLength=60,Margin=new Thickness(0,0,10,6),ToolTip="输入口令，按回车执行"};
  input.KeyDown+=async (s,e)=>{if(e.Key==Key.Enter){e.Handled=true;await Safe(()=>Submit(input.Text));}};
  var hint=T("输入口令，例如「打开计算器」",15,"#8291AB");hint.IsHitTestVisible=false;hint.Margin=new Thickness(15,0,0,6);
  input.TextChanged+=delegate{hint.Visibility=input.Text==""?Visibility.Visible:Visibility.Hidden;};
  var box=new Grid();box.Children.Add(input);box.Children.Add(hint);
  
  read.Unchecked+=delegate{if(media!=null||feedback!=null)StopAudio();};
  listen=B("说话   F8",Listen,true);listen.Height=45;
  var send=B("执行",()=>Submit(input.Text));send.Height=45;send.Margin=new Thickness(0,0,0,6);
  reply=T("等待指令",16,Ink,true);
  speaking=T("点击说话后听取一句口令，按 Esc 取消。",13,Sub);
  var output=new Border{Child=V(Space(reply,6),speaking),CornerRadius=new CornerRadius(9),Padding=new Thickness(16,13,16,13),Background=C("#F2F6FE")};
  recent=V();
  var head=Card(Space(Line(T("电脑快捷操作",18,Ink,true),T("Windows 离线识别",13,Sub)),16),Line(box,listen,send),
    Space(T("本页语音支持 8 条电脑操作和 3 条演讲准备口令。控制手机或平板请进入语音控制。",13,Sub),12,6),output);
  var scene=Card(Heading("演讲准备"),Space(T("打开平板课件，设置手机倒计时，同时最大化电脑窗口。",14,Sub),15),
    Flow(scenes.Select((x,i)=>B(new[]{"1 分钟","3 分钟","5 分钟"}[i],()=>Submit(x),i==1)).ToArray()),Choices(cmd.Skip(20)));
  var log=Card(Space(Line(T("最近操作",17,Ink,true),Do("查看记录",()=>Go(7))),6),recent);
  RefreshRecent();
  return V(head,Card(Space(Line(T("本机指令",16,Ink,true),local)),Choices(pc)),Cols(scene,log));
 }
 WrapPanel Choices(IEnumerable<string> words){
  return Flow(words.Select(word=>B(word,()=>Submit(word))).ToArray());
 }
 StackPanel CommandsPage(){
  controls[0]=T("未连接",14,Sub);controls[1]=T("未连接",14,Sub);
  receipt=T("",14,Sub);
  return V(Card(Line(T("24 条中文语音指令",18,Ink,true),Do("返回语音控制",()=>Go(0),true)),Space(T("点击口令可带回首页练习。说完后再按一次 F8 才会发送。",14,Sub),0,6)),
    Card(Space(Line(T("平板课件    10 条",16,Ink,true),controls[1])),PromptButtons(0,10)),
    Card(Space(Line(T("手机计时    10 条",16,Ink,true),controls[0])),PromptButtons(10,10)),
    Card(Heading("手机与平板联动    4 条"),PromptButtons(20,4)),
    Card(Heading("手动控制"),T("点击下方按钮直接执行，无需说话。",13,Sub),Space(receipt,8,5),Choices(cmd),B("讲解当前页",()=>Work(()=>Send(5,null,true)))));
 }
 WrapPanel PromptButtons(int start,int count){
  return Flow(Enumerable.Range(start,count).Select(i=>Do(cmd[i],()=>{promptId=i;Go(0);})).ToArray());
 }
 SpeechRecognitionEngine Grammar(){
  var culture=System.Globalization.CultureInfo.GetCultureInfo("zh-CN");
  var engine=new SpeechRecognitionEngine(culture);
  var grammar=new GrammarBuilder{Culture=culture};
  grammar.Append(new Choices(pc.Concat(scenes).ToArray()));
  engine.LoadGrammar(new Grammar(grammar));
  engine.InitialSilenceTimeout=TimeSpan.FromSeconds(5);engine.BabbleTimeout=TimeSpan.FromSeconds(5);
  return engine;
 }
 Task Listen(){
  if(mic!=null){mic.RecognizeAsyncCancel();return Task.CompletedTask;}
  if(page!=8)Go(8);
  return Work(async ()=>{
   listen.Content="取消   Esc";reply.Text="正在打开麦克风…";speaking.Text="Windows 离线中文识别 · 8 条电脑操作与 3 条演讲准备口令";
   string result="";
   try{
    mic=Grammar();
    var done=new TaskCompletionSource<RecognitionResult>();
    mic.RecognizeCompleted+=(s,e)=>{
     if(e.Error!=null)done.TrySetException(e.Error);
     else done.TrySetResult(e.Cancelled?null:e.Result);
    };
    mic.SetInputToDefaultAudioDevice();reply.Text="正在听…";
    mic.RecognizeAsync(RecognizeMode.Single);
    var heard=await done.Task;
    if(heard!=null&&heard.Confidence>=0.65)result=heard.Text;
   }finally{
    if(mic!=null&&!closing)mic.Dispose();mic=null;listen.Content="说话   F8";reply.Text="未收到清晰口令，没有执行。";
   }
   if(result!="")await Dispatch(result);
  });
 }
 Task Submit(string text){return Work(()=>Dispatch(text));}
 async Task Dispatch(string request){
  input.Text=request;
  string name=System.Text.RegularExpressions.Regex.Replace(request,@"[\s，。？！,!?]","").Replace("请","").Replace("帮我","").Replace("一下","").Replace("1","一").Replace("3","三").Replace("5","五").Replace("分钟的演讲","分钟演讲");
  int id=Array.IndexOf(cmd,name),idx=Array.IndexOf(scenes,name);
  if(id>=0){await Send(id);return;}
  string msg="";
  if(idx>=0){
   if(!await Check()||!Online("phone")||!Online("pad")){Result(name,"请先连接手机和平板。",false);return;}
   string timer=S(Obj(state,"states"),"phone");
   if(!timer.StartsWith("准备计时")&&!timer.StartsWith("时间到")){Result(name,"手机尚未就绪，请检查计时状态。",false);return;}
   var pad=await Api("run",new{id=0,mode="live"});
   if(!Yes(pad,"ok")){Result(name,S(pad,"text"),false);return;}
   reply.Text="平板已打开课件，正在设置手机…";
   var phone=await Api("run",new{id=15+idx,mode="live"});
   if(!Yes(phone,"ok")){Result(name,"平板已打开课件。"+S(phone,"text"),false);return;}
   w.WindowState=WindowState.Maximized;msg="课件已打开，"+name.Substring(2,3)+"倒计时已就绪，电脑已最大化。";
  }else switch(name){
   case "打开记事本": case "打开计算器":
    Process.Start(Path.Combine(Environment.SystemDirectory,name=="打开记事本"?"notepad.exe":"calc.exe"));msg="已请求"+name+"。";break;
   case "打开课程报告":
    var file=At(@"课程报告\扩展版\项目作者_0000000000_语音人机交互设计_57页.pdf");
    if(!File.Exists(file))throw new Exception("找不到课程报告。");
    Process.Start(new ProcessStartInfo(file){UseShellExecute=true});msg="已请求打开课程报告。";break;
   case "窗口置顶":case "取消置顶":w.Topmost=name=="窗口置顶";local.Text=w.Topmost?"窗口已置顶":"可以控制";msg=w.Topmost?"窗口已置顶。":"已取消置顶。";break;
   case "最大化窗口":case "还原窗口":w.WindowState=name=="最大化窗口"?WindowState.Maximized:WindowState.Normal;msg="已"+name+"。";break;
   case "现在几点":msg="现在是"+DateTime.Now.ToString("H点m分")+"。";break;
   default:Result(request,"没有匹配到口令，请到指令控制查看。",false);return;
  }
  Result(name,msg,true);
  if(read.IsChecked==true&&Yes(state,"vits"))await Speak(msg);
 }
 async Task Send(int id,string task=null,bool explain=false,Stopwatch watch=null){
  bool fromMic=watch!=null;
  if(!fromMic)watch=Stopwatch.StartNew();
  if(preview.IsChecked==true){await Simulate(id,explain,fromMic?watch:null);return;}
  reply.Text=receipt.Text="正在等待设备回复…";
  D r=await Api("run",new{id,task,mode=brief.IsChecked==true?"brief":"live",explain});
  string name=explain?"讲解当前页":cmd[id];
  Result(name,S(r,"text"),Yes(r,"ok"));
  if(fromMic)ShowReply(r);
  if(read.IsChecked==true&&Yes(state,"vits")){
   Say("正在合成设备反馈…");
   if(Yes(state,"stream")&&Yes(r,"live")){
    if(await StreamReply(r,watch,fromMic))return;
   }
   var audio=await Bytes("synth/"+S(r,"task"),null,fromMic?(Action<HttpResponseMessage>)SpokenMeta:null);
   if(read.IsChecked==true&&!closing)Play(audio,S(r,"spoken"),S(r,"task"),watch,null,fromMic);
  }
 }
 void Result(string key,string msg,bool ok){
  reply.Text=msg;reply.Foreground=C(ok?Ink:"#AD432F");
  speaking.Text=Now()+"     "+key;receipt.Text=key+"    ·    "+msg;Say(msg,!ok);
  if(!test)File.AppendAllText(localLog,json.Serialize(new{at=DateTime.Now.ToString("MM-dd HH:mm:ss"),key,msg,ok})+Environment.NewLine);
  RefreshRecent();
 }
 void RefreshRecent(){
  recent.Children.Clear();
  if(File.Exists(localLog)){
   foreach(var r in File.ReadLines(localLog).Reverse().Take(3)){
    var row=json.Deserialize<D>(r);
    var label=T(S(row,"key"),14,Ink,true);label.TextTrimming=TextTrimming.CharacterEllipsis;label.TextWrapping=TextWrapping.NoWrap;
    var detail=T(S(row,"msg"),12,Sub);detail.TextWrapping=TextWrapping.NoWrap;detail.TextTrimming=TextTrimming.CharacterEllipsis;
    recent.Children.Add(Space(V(Line(label,T(S(row,"at").Split(' ').Last(),12,Sub)),detail),8));
   }
  }
  if(recent.Children.Count==0)recent.Children.Add(V(Space(T("暂无操作记录",15,Ink,true)),T("可以先试试「现在几点」，听听自己的合成音色。",14,Sub)));
 }

}
