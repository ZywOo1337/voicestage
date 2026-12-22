using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using D=System.Collections.Generic.Dictionary<string,object>;

sealed partial class Desk {
 Button wakeButton;
 ComboBox wakeDevice;
 ProgressBar wakeLevel;
 bool devicesLoading;
 async Task LoadWakeInputs(){
  if(test||devicesLoading||wakeDevice.Items.Count>1)return;
  devicesLoading=true;
  try{
   var data=await RobotCall(new{mode="microphones"});
   if(!closing&&data.ContainsKey("devices"))foreach(var dev in Rows(data["devices"])){
    string name=S(dev,"name");
    var input=new ComboBoxItem{Content=name,Tag=S(dev,"id"),ToolTip=name};
    wakeDevice.Items.Add(input);
    if(!wakeOn&&rec==null&&wakeDevice.SelectedIndex==0&&name.Contains("Realtek")&&name.Contains("麦克风阵列"))
     wakeDevice.SelectedItem=input;
   }
  }catch{if(!closing)wakeHint.Text="可使用系统默认麦克风。";}
  finally{devicesLoading=false;}
 }
 TextBlock wakeTitle,wakeHint;
 bool wakeOn;
 bool wakeSimulation;
 bool confirmSimulation,confirmedInTest;
 bool wakeAnswered;
 async Task TestWake(){
  if(!test)throw new Exception("仅限本机测试");
  wakeSimulation=true;
  confirmSimulation=Array.IndexOf(Environment.GetCommandLineArgs(),"--confirm-test")>=0;
  bool cold=Array.IndexOf(Environment.GetCommandLineArgs(),"--cold-test")>=0;
  if(!cold&&(!await Check()||!Yes(state,"vits")))throw new Exception("需要本人音色服务");
  var elapsed=Stopwatch.StartNew();
  Go(9);
  if(Array.IndexOf(Environment.GetCommandLineArgs(),"--stage")>=0)SetStage(true);
  var session=ToggleWake();
  var sw=Stopwatch.StartNew();
  while(sw.Elapsed.TotalSeconds<48&&!session.IsCompleted){
   if(wakeAnswered&&robotReply.Text.Contains("预演")&&(confirmSimulation?confirmedInTest:robotSound.Text.Contains("本人音色播报"))&&
      (feedback!=null||media!=null)){
    Snap(confirmSimulation?"wake-confirmed":"wake-response");break;
   }
   await Task.Delay(50);
  }
  bool ok=wakeAnswered&&(confirmSimulation?confirmedInTest&&robotHeard.Text=="挥手问好":robotHeard.Text=="查询机器人状态"&&robotSound.Text.Contains("本人音色播报"))&&
          robotReply.Text.Contains("预演")&&(feedback!=null||media!=null);
  var note=(cold?"本机冷启动 "+firstListenMs+" ms，回放 "+elapsed.ElapsedMilliseconds+" ms / ":"")+wakeHint.Text+" / "+robotHeard.Text+" / "+robotSound.Text;
  StopWake();await session;
  if(!ok||wakeOn||robotAsr!=null)throw new Exception("唤醒联调失败 "+note);
  File.WriteAllText(Path.Combine(Log,cold?"cold-"+(confirmSimulation?"confirm.txt":"query.txt"):confirmSimulation?"confirm-test.txt":"wake-test.txt"),DateTime.Now+"  "+note,Encoding.UTF8);
 }
 int wakeEpoch;
 long firstListenMs=-1;
 Stopwatch wakeTimer=new Stopwatch();
 bool WakeActive(int epoch){return wakeOn&&epoch==wakeEpoch&&!closing&&page==9;}

 FrameworkElement WakePanel(){
  wakeTitle=T("语音唤醒",18,Ink,true);
  wakeHint=T("喊「夸父」，听到「我在」后说指令",13,Sub);
  wakeButton=B("开启唤醒",ToggleWake,true);wakeButton.Height=39;
  wakeButton.Margin=new Thickness(0);wakeButton.Padding=new Thickness(3);
  wakeDevice=new ComboBox{Style=(Style)w.FindResource("RobotPicker"),ToolTip="唤醒和 F8 使用同一个麦克风"};
  wakeDevice.Items.Add(new ComboBoxItem{Content="系统默认麦克风",Tag=""});wakeDevice.SelectedIndex=0;
  wakeLevel=new ProgressBar{Height=3,Maximum=100,BorderThickness=new Thickness(0),Foreground=C(Teal),Background=C("#D5E2FA")};
  var wave=RobotGlyph("M1,12 V16 M6,9 V19 M11,4 V24 M16,8 V20 M21,1 V27 M26,10 V18 M31,6 V22 M36,12 V16",Blue,31);
  wave.Margin=new Thickness(0,0,10,0);
  var title=new DockPanel();title.Children.Add(wave);title.Children.Add(wakeTitle);
  return V(Space(title,4),Space(wakeHint,12),Space(wakeDevice,3),Space(wakeLevel,11),Cols(wakeButton,robotMic));
 }
 void WakeInputs(bool listening){
  wakeDevice.IsEnabled=robotButtons.IsEnabled=robotRoute.IsEnabled=hotspot.IsEnabled=robotMic.IsEnabled=robotVoice.IsEnabled=!listening;
  robotLine.IsEnabled=true;
 }
 void StopWake(string tip="语音唤醒已关闭"){
  if(!wakeOn)return;
  if(stageConfirm!=null){robotReply.Text="已取消，未发送。";stageConfirm=null;}
  wakeOn=false;wakeEpoch++;cancelRobotCue=true;
  var worker=robotAsr;robotAsr=null;
  if(worker!=null){
   try{if(!worker.HasExited)worker.Kill();}catch{}
   worker.Dispose();
  }
  StopAudio();
  wakeButton.Content="开启唤醒";
  wakeLevel.Value=0;
  wakeTitle.Text=tip;wakeTitle.Foreground=C(Ink);
  wakeHint.Text="喊「夸父」，听到「我在」后说指令";
  if(!working)WakeInputs(false);
 }
 async Task<bool> WaitPersonalVoice(Func<bool> active,Action<string> show){
  if(Yes(state,"vits"))return true;
  if(test&&state==null)return false;
  if(!loading&&!test&&state==null)Run(Launch);
  var timer=Stopwatch.StartNew();
  while(active()&&timer.Elapsed.TotalSeconds<160){
   if(Yes(state,"vits"))return true;
   if(S(state,"speaker")=="系统试播")break;
   show("正在加载本人音色    "+(int)timer.Elapsed.TotalSeconds+" 秒");
   await Task.Delay(420);
  }
  return false;
 }
 async Task<D> WakeListen(int epoch,bool first,string pending=null){
  StartRobotAsr();
  var worker=robotAsr;
  if(worker==null)throw new Exception("离线识别服务无法启动");
  string device=(string)((ComboBoxItem)wakeDevice.SelectedItem).Tag;
  await worker.StandardInput.WriteLineAsync((pending!=null?"@confirm:"+pending+":":first?"@wake:":"@command:")+device);
  const string prefix="VOICE_STAGE_ASR=";
  bool ready=false;
  var window=new Stopwatch();
  Task limit=null;
  while(WakeActive(epoch)){
   var next=worker.StandardOutput.ReadLineAsync();
   if(limit!=null&&await Task.WhenAny(next,limit)!=next)
    throw new Exception("确认收音超时，动作已取消");
   if(!ready&&await Task.WhenAny(next,Task.Delay(19000))!=next)
    throw new Exception("麦克风或识别服务超时");
   string line=await next;
   if(!WakeActive(epoch))break;
   if(line==null)throw new Exception("语音服务已退出，请重新开启");
   if(!line.StartsWith(prefix))continue;
   var info=json.Deserialize<D>(line.Substring(prefix.Length));
   string phase=S(info,"phase");
   if(phase=="miss"){wakeHint.Text="听到声音了，请单独喊「夸父」，等我回答再说指令。";continue;}
   if(phase=="level"){wakeLevel.Value=Convert.ToInt32(info["value"]);continue;}
   wakeLevel.Value=0;
   if(phase=="error")throw new Exception(S(info,"message"));
   if(phase=="listening"){
    if(ready)throw new Exception("收音状态已变化，已取消");
    ready=true;
    if(first&&firstListenMs<0)firstListenMs=wakeTimer.ElapsedMilliseconds;
    if(pending!=null){
     window.Start();stageConfirm=window;limit=Task.Delay(6000);
     wakeTitle.Text="请说「确认」或「取消」";
     wakeTitle.Foreground=C(Blue);
     wakeHint.Text=RobotName(pending)+"   ·   5 秒内回答";
     robotReply.Text="等待语音确认";
     robotSound.Text=robotReal?"真机   ·   确认前请核对活动范围与急停看守":"本机预演";
     if(confirmSimulation)Snap("wake-confirm");
     continue;
    }
    wakeTitle.Text=first?"正在听唤醒词「夸父」":"我在，请说一条指令";
    wakeTitle.Foreground=C(Teal);
    wakeHint.Text=first?"听到「我在」后说指令   ·   Esc 关闭":"8 秒内说指令   ·   说「取消」结束";
    continue;
   }
   if(!ready)throw new Exception("语音输入未就绪");
   if(pending!=null&&window.ElapsedMilliseconds>=5000)return new D{{"phase","timeout"}};
   return info;
  }
  throw new OperationCanceledException();
 }
 async Task<bool> ConfirmByVoice(int epoch,string op,byte[] question,string questionText){
  if(!WakeActive(epoch)||cancelRobotCue)return false;
  wakeTitle.Text="正在询问「"+RobotName(op)+"」";
  wakeHint.Text="播报结束后再确认";
  robotReply.Text=questionText;
  await WakePlay(epoch,question,questionText);
  await Task.Delay(150);
  if(!WakeActive(epoch)||cancelRobotCue)return false;
  D response;
  try{response=await WakeListen(epoch,false,op);}finally{stageConfirm=null;}
  if(!WakeActive(epoch)||cancelRobotCue)return false;
  string phase=S(response,"phase"),text=S(response,"text");
  bool exact=text=="确认";
  if(phase!="confirm"||!Yes(response,"ok")||S(response,"op")!=op||!exact){
   robotReply.Text=phase=="timeout"?"确认超时，未发送":phase=="cancel"?"已取消，未发送":"确认口令不匹配，未发送";
   robotReply.Foreground=C(Sub);robotStamp.Text=Now();robotSound.Text="";
   return false;
  }
  if(confirmSimulation)confirmedInTest=true;
  wakeTitle.Text="已确认「"+RobotName(op)+"」";
  wakeHint.Text="处理中，已暂停收音";
  return true;
 }
 async Task WakePlay(int epoch,byte[] audio,string text){
  if(!WakeActive(epoch))return;
  if(audio==null)throw new Exception("个人音色合成未就绪");
  bool ended=false;
  Play(audio,text,null,null,()=>{ended=true;},true);ShowStageSpeech(text);
  while(WakeActive(epoch)&&(media!=null||feedback!=null))await Task.Delay(24);
  if(WakeActive(epoch)&&!ended)throw new Exception("播报未完成，请确认电脑输出设备");
 }
 async Task ToggleWake(){
  if(wakeOn){StopWake();return;}
  if(working||rec!=null||closing||page!=9){Say("请先结束当前任务。",true);return;}
  if(test&&!wakeSimulation)return;
  firstListenMs=-1;wakeTimer.Restart();
  StopAudio();wakeOn=true;cancelRobotCue=false;
  int epoch=++wakeEpoch;
  read.IsChecked=true;
  WakeInputs(true);
  wakeButton.Content="关闭唤醒";
  wakeTitle.Text="正在准备「我在」";wakeTitle.Foreground=C(Blue);
  wakeHint.Text="正在准备语音输入…";
  try{
   var answer=await RobotSpeech("我在。",()=>WakeActive(epoch),msg=>wakeTitle.Text=msg);
   if(!WakeActive(epoch))return;
   if(answer==null||answer.Length<1000)throw new Exception("未取得完整的唤醒应答");
   while(WakeActive(epoch)){
    WakeInputs(true);
    var heard=await WakeListen(epoch,true);
    if(!WakeActive(epoch))return;
    if(S(heard,"phase")!="wake"||S(heard,"text")!="夸父"||!Yes(heard,"ok"))continue;
    wakeTitle.Text="夸父    ·    我在";wakeHint.Text="本人音色应答中，已暂停收音。";
    robotHeard.Text="夸父";robotReply.Text="我在。";robotReply.Foreground=C(Teal);
    robotStamp.Text=Now();robotSound.Text="本人音色    ·    等待下一句";
    await WakePlay(epoch,answer,"我在。");
    if(wakeSimulation){wakeAnswered=true;Snap("wake-answer");}
    if(!WakeActive(epoch))return;
    var command=await WakeListen(epoch,false);
    if(WakeActive(epoch)&&S(command,"phase")=="command"&&!Yes(command,"ok")){
     robotHeard.Text=S(command,"text","未听清");
     robotReply.Text="没有匹配到完整口令，未发送。可以直接再说一次。";
     wakeTitle.Text="正在回应，请稍候";wakeHint.Text="收音暂停中";
     var prompt=await RobotSpeech("请再说一遍指令。",()=>WakeActive(epoch),msg=>wakeTitle.Text=msg);
     await WakePlay(epoch,prompt,"请再说一遍指令。");
     if(!WakeActive(epoch))return;
     command=await WakeListen(epoch,false);
    }
    if(!WakeActive(epoch))return;
    string phase=S(command,"phase"),op=S(command,"op");
    if(phase=="timeout"||phase=="cancel"){
     robotReply.Text=phase=="cancel"?"已取消，未发送。":"没有听到指令，请重新喊「夸父」。";continue;
    }
    if(phase!="command"||!Yes(command,"ok")||op==""){
     robotHeard.Text=S(command,"text","没有听清");
     robotReply.Text="未识别完整口令，没有发送。请重新喊「夸父」。";
     wakeTitle.Text="没有听清，正在回应";wakeHint.Text="未发送机器人请求";
     var retry=await RobotSpeech("没听清，请重新喊夸父。",()=>WakeActive(epoch),msg=>wakeTitle.Text=msg);
     await WakePlay(epoch,retry,"没听清，请重新喊夸父。");
     continue;
    }
    wakeTitle.Text="正在处理「"+RobotName(op)+"」";
    wakeHint.Text="处理中，已暂停收音";
    await Work(()=>RobotRequest(op,null,epoch));
    if(!WakeActive(epoch))return;
    WakeInputs(true);
    while(WakeActive(epoch)&&(media!=null||feedback!=null))await Task.Delay(50);
    await Task.Delay(180);
   }
  }catch(Exception e){
   if(WakeActive(epoch)){
    StopWake("唤醒已暂停");wakeHint.Text=e.Message;Say(e.Message,true);
   }
  }finally{if(WakeActive(epoch))StopWake();}
 }
}
