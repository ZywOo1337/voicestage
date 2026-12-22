using System;
using System.IO;
using System.Text;
using System.Diagnostics;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Linq;
using D=System.Collections.Generic.Dictionary<string,object>;

sealed partial class Desk {
 Process robotAsr;
 void StartRobotAsr(){
  try{
   if(robotAsr!=null&&!robotAsr.HasExited)return;
   if(robotAsr!=null)robotAsr.Dispose();
   var ps=new ProcessStartInfo(At(".venv/Scripts/python.exe"),"-u kuavo/client.py --listen"+(test&&wakeSimulation?" --replay"+(confirmSimulation?" --confirm-test":""):"")){
    WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,
    RedirectStandardOutput=true,RedirectStandardInput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8};
   ps.EnvironmentVariables["PYTHONUTF8"]="1";
   robotAsr=Process.Start(ps);robotAsr.BeginErrorReadLine();
  }catch{robotAsr=null;Say("无法加载语音识别，可使用手动操作。",true);}
 }
 async Task<D> RobotListen(byte[] wav){
  StartRobotAsr();
  if(robotAsr==null)throw new Exception("本机语音识别未就绪。");
  const string prefix="VOICE_STAGE_ASR=";
  var deadline=Task.Delay(16000);
  await robotAsr.StandardInput.WriteLineAsync(Convert.ToBase64String(wav));
  while(!closing){
   var next=robotAsr.StandardOutput.ReadLineAsync();
   if(await Task.WhenAny(next,deadline)!=next){
    CloseChild(robotAsr);robotAsr=null;throw new Exception("识别超时，未发送。");
   }
   string line=await next;
   if(line==null)throw new Exception("请检查本机 SenseVoice 模型和 Python 环境。");
   if(line.StartsWith(prefix))return json.Deserialize<D>(line.Substring(prefix.Length));
  }
  throw new OperationCanceledException();
 }
 ComboBox robotRoute;
 TextBox hotspot;
 FrameworkElement hotspotRow,draftRow;
 TextBox robotLine;
 CheckBox robotVoice;
 bool cancelRobotCue;
 StackPanel draftSteps;
 System.Windows.Threading.DispatcherTimer draftTimer;
 string robotAddress {get{return robotRoute.SelectedIndex==1?hotspot.Text.Trim():"";}}
 Button robotMic;
 StackPanel robotButtons;
 TextBlock robotState,robotPower,robotGait,robotHeard,robotReply,robotMode,robotHint,robotStamp,robotSound;
 bool robotReal {get{return robotRoute.SelectedIndex>0;}}
 string robotHost {get{return robotRoute.SelectedIndex==1?"kuavo-hand-lower":"kuavo-lower-via-upper";}}
 string RobotName(string op){
  switch(op){
   case "status":return "查询机器人状态";
   case "battery":return "查询机器人电量";
   case "gestures":return "查询可用手势";
   case "wave":return "挥手问好";
   case "salute":return "双手抱拳";
   case "praise":return "抬手点赞";
   case "victory":return "剪刀手";
   case "highsix":return "抬手比六";
   case "highv":return "抬手剪刀手";
   case "like":return "右手点赞";
   case "open":return "张开右手";
   case "fist":return "右手握拳";
   case "six":return "右手比六";
   default:throw new ArgumentException("未识别的机器人口令");
  }
 }
 Border RobotCard(params UIElement[] items){
  var c=Card(items);c.Padding=new Thickness(18,15,18,15);c.Margin=new Thickness(0,0,0,12);return c;
 }
 FrameworkElement RobotGlyph(string path,string color,int size){
  return new Viewbox{Width=size,Height=size,Child=new System.Windows.Shapes.Path{
   Data=Geometry.Parse(path),Stroke=C(color),StrokeThickness=1.7,StrokeLineJoin=PenLineJoin.Round,
   StrokeStartLineCap=PenLineCap.Round,StrokeEndLineCap=PenLineCap.Round}};
 }
 FrameworkElement RobotRow(string label,string icon,params string[] ops){
  var dock=new DockPanel{Margin=new Thickness(0,0,0,8)};
  var g=RobotGlyph(icon,"#5272B1",17);g.Margin=new Thickness(0,0,10,0);
  var tag=new DockPanel{Width=103};tag.Children.Add(g);tag.Children.Add(T(label,13,Sub,true));
  dock.Children.Add(tag);
  var row=new System.Windows.Controls.Primitives.UniformGrid{Rows=1};
  foreach(var op in ops){
   var b=RobotAction(op);b.FontSize=13;b.Height=36;b.Padding=new Thickness(2,4,2,4);
   b.Margin=new Thickness(4,0,4,0);b.Background=C(IsDraft(op)?"#F1F0FF":"#EFF4FB");
   b.Foreground=C(IsDraft(op)?"#5946A1":"#223C62");
   row.Children.Add(b);
  }
  dock.Children.Add(row);
  return dock;
 }
 StackPanel RobotPage(){
  robotRoute=new ComboBox{Width=170,Style=(Style)w.FindResource("RobotPicker"),Margin=new Thickness(12,0,8,0)};
  robotRoute.Items.Add("本机预演");
  robotRoute.Items.Add("真机 · 直连下位机");
  robotRoute.Items.Add("真机 · 上位机转接");
  robotMode=T("Kuavo 4 Pro",16,Ink,true);robotHint=T("",12,Sub);
  robotState=T("—",13,Ink,true);robotPower=T("—",13,Ink,true);robotGait=T("—",13,Ink,true);
  robotHeard=T("",17,Ink,true);robotReply=T("",15,Ink,true);
  robotStamp=T("",12,Sub);robotSound=T("",12,Sub);
  robotMic=B("按键说话   F8",ToggleRecord);
  robotMic.Background=C("#E0E9FD");robotMic.Foreground=C("#2B4F95");robotMic.Height=39;
  robotMic.Padding=new Thickness(3);robotMic.Margin=new Thickness(0);
  draftRow=RobotRow("抬臂预演","M3,7 L12,2 21,7 21,17 12,22 3,17 Z M3,7 L12,12 21,7 M12,12 V22","highsix","highv");
  robotButtons=V(
   RobotRow("查询","M2,12 A10,10 0 1 0 22,12 A10,10 0 1 0 2,12 M5,12 H9 L11,7 14,17 16,12 H19","status","battery","gestures"),
   RobotRow("手臂","M3,20 V10 L6,4 11,3 13,7 9,9 8,13 Q17,7 21,14 Q24,22 3,20 Z","wave","salute","praise"),
   RobotRow("右手","M7,13 V5 Q8.5,2 10,5 V10 3 Q11.5,0 13,3 V10 4 Q14.5,1 16,4 V11 7 Q18,4 19,7 V15 Q19,22 13,22 H11 Q8,22 6,19 L2,13 Q2,10 5,12 L7,14","six","victory","like","open","fist"),draftRow);
  robotVoice=new CheckBox{Content="本人音色",FontSize=13,VerticalAlignment=VerticalAlignment.Center,Margin=new Thickness(0,0,15,0)};
  robotVoice.SetBinding(CheckBox.IsCheckedProperty,new System.Windows.Data.Binding("IsChecked"){Source=read,Mode=System.Windows.Data.BindingMode.TwoWay});
  robotLine=new TextBox{MaxLength=36,Height=34,Padding=new Thickness(9,4,9,4),FontSize=13};
  var tip=T("自定义动作台词（选填）",13,"#8494AA");
  tip.IsHitTestVisible=false;tip.Margin=new Thickness(11,0,0,0);
  robotLine.TextChanged+=delegate{tip.Visibility=robotLine.Text.Length==0?Visibility.Visible:Visibility.Collapsed;};
  var lineBox=new Grid();lineBox.Children.Add(robotLine);lineBox.Children.Add(tip);
  var speechRow=new DockPanel{Margin=new Thickness(0,4,4,0)};
  speechRow.Children.Add(robotVoice);speechRow.Children.Add(lineBox);
  draftSteps=V();HideRobotDraft();
  var note=Do("操作说明",()=>Process.Start(new ProcessStartInfo("notepad.exe","\""+At("kuavo/使用说明.txt")+"\""){UseShellExecute=false}));
  note.FontSize=12;note.Background=Brushes.Transparent;note.Foreground=C(Blue);note.Margin=new Thickness(0);note.Padding=new Thickness(6,3,6,3);
  hotspot=new TextBox{Width=154,MaxLength=15,FontSize=13,Height=33,Padding=new Thickness(9,4,9,4),ToolTip="留空使用原 SSH 配置"};
  hotspotRow=Space(Line(T("下位机 IPv4（选填）",13,Sub),hotspot),0,8);
  hotspot.TextChanged+=delegate{ResetRobot();};
  var bot=RobotGlyph("M4,6 H20 Q23,6 23,9 V18 Q23,21 20,21 H4 Q1,21 1,18 V9 Q1,6 4,6 M12,6 V2 M10,2 H14 M7,12 V15 M17,12 V15 M-1,11 V16 M25,11 V16",Blue,24);
  var model=new DockPanel{Width=178,VerticalAlignment=VerticalAlignment.Center};
  model.Children.Add(new Border{Background=C("#EAF0FF"),CornerRadius=new CornerRadius(10),Width=40,Height=40,Child=bot,Margin=new Thickness(0,0,11,0)});
  model.Children.Add(V(Space(robotMode,2),robotHint));
  var probe=B("只读检查",()=>Work(RobotInspect));probe.Height=35;probe.Margin=new Thickness(0);probe.FontSize=13;probe.Padding=new Thickness(12,4,12,4);
  var stats=Cols(V(Space(T("控制器",12,Sub),3),robotState),V(Space(T("步态",12,Sub),3),robotGait),V(Space(T("电量",12,Sub),3),robotPower));
  var strip=new DockPanel();strip.Children.Add(model);strip.Children.Add(stats);
  var mode=RobotCard(Line(strip,robotRoute,probe),hotspotRow);
  var talk=RobotCard(WakePanel());
  talk.Background=new LinearGradientBrush((Color)ColorConverter.ConvertFromString("#F2F7FF"),(Color)ColorConverter.ConvertFromString("#E7EEFF"),32);
  talk.BorderBrush=C("#D3E0FD");
  var result=RobotCard(Space(Line(T("本次交互",15,Ink,true),robotStamp),17),
    Space(robotHeard,13),Space(new Border{Background=C("#E8EEF7"),Height=1},13),Space(robotReply,10),robotSound);
  var startup=B("启动与站立",()=>Work(OpenStartup));
  startup.Foreground=C(Blue);startup.FontSize=13;startup.Padding=new Thickness(13,6,13,6);startup.Margin=new Thickness(0,0,8,0);
  var actions=RobotCard(Space(Line(T("快捷指令",16,Ink,true),startup,note),10),robotButtons,speechRow);
  robotRoute.SelectionChanged+=delegate{ResetRobot();};
  robotRoute.SelectedIndex=0;
  return V(mode,Cols(talk,result),draftSteps,actions);
 }
 Button RobotAction(string op){return B(RobotName(op),()=>Work(()=>RobotRequest(op,null)));}
 static bool IsArm(string op){return op=="wave"||op=="salute"||op=="praise";}
 static bool IsDraft(string op){return op=="highsix"||op=="highv";}
 void ResetRobot(){
  stageSpeech=null;
  StopWake();
  hotspotRow.Visibility=robotRoute.SelectedIndex==1?Visibility.Visible:Visibility.Collapsed;
  draftRow.Visibility=robotReal?Visibility.Collapsed:Visibility.Visible;
  HideRobotDraft();
  if(page==9){StopAudio();Say(robotReal?"真机模式，仅在发出指令时连接下位机。":"本机预演不会连接机器人。");}
  robotPower.ToolTip=null;robotState.Text=robotPower.Text=robotGait.Text="—";robotStamp.Text="";
  robotHint.Text=robotReal?"真机控制":"模拟环境";
  robotHint.Foreground=C(robotReal?"#A45118":Blue);
  robotHeard.Text="等待指令";
  robotReply.Foreground=C(Sub);robotReply.Text="试试「查询机器人状态」";
  robotSound.Text="";
 }
 void ShowRobotStatus(D snapshot){
  robotState.Text=S(snapshot,"state","—").Replace("控制器已启动","已启动").Replace("控制器未启动","未启动");
  robotGait.Text=S(snapshot,"gait","—").Replace("原地站立模式","原地站立");
  string power=S(snapshot,"battery");
  robotPower.ToolTip=power==""?null:power;
  robotPower.Text=power==""?"—":power.Replace("左电池 ","").Replace("右电池 ","").Replace("   /   "," / ");
 }
 async Task RobotInspect(){
  StopWake();
  if(test&&robotReal)throw new Exception("测试模式禁止真机请求");
  HideRobotDraft();
  robotButtons.IsEnabled=hotspot.IsEnabled=robotRoute.IsEnabled=robotMic.IsEnabled=false;
  try{
   robotReply.Text=robotReal?"正在只读查询下位机和动作列表…":"正在检查本机配置…";
   robotStamp.Text=robotSound.Text="";
   robotPower.ToolTip=null;robotState.Text=robotPower.Text=robotGait.Text="—";
   var res=await RobotCall(new{mode=robotReal?"real":"preview",host=robotHost,address=robotAddress,op="inspect"});
   if(closing)return;
   ShowRobotStatus(res);
   string info=S(res,"report",S(res,"message"));
   if(robotReal)info="连接路线    "+S(res,"route",robotHost)+" "+robotAddress+(S(res,"route",robotHost)!=robotHost?"（直连未响应，已尝试中转）":"")+"\n\n"+info;
   robotReply.Text=S(res,"message");
   robotReply.Foreground=C(Yes(res,"ok")?Teal:"#A45118");
   robotHeard.Text=robotReal?"只读检查 · 机器人":"只读检查 · 本机";
   robotStamp.Text=Now();
   robotSound.Text=robotReal?"本次路线   "+S(res,"route",robotHost):"仅检查配置文件和模型是否存在。";
   if(test)return;
   var path=At(robotReal?"runs/kuavo/现场只读检查.txt":"runs/kuavo/本机准备检查.txt");
   Directory.CreateDirectory(Path.GetDirectoryName(path));
   File.WriteAllText(path,DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")+"    "+S(res,"route")+Environment.NewLine+info,Encoding.UTF8);
   var body=new TextBox{Text=info,IsReadOnly=true,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,
     TextWrapping=TextWrapping.Wrap,FontSize=15,Padding=new Thickness(16),Background=Brushes.White};
   body.Style=null;
   var pane=new Window{Owner=w,Title="Kuavo 只读检查    ·    已保存至 runs/kuavo",Width=660,Height=490,
     WindowStartupLocation=WindowStartupLocation.CenterOwner,Content=body,FontFamily=w.FontFamily};
   pane.ShowDialog();
  }finally{robotButtons.IsEnabled=hotspot.IsEnabled=robotRoute.IsEnabled=robotMic.IsEnabled=true;}
 }
 void RobotCapture(bool live){
  wakeDevice.IsEnabled=hotspot.IsEnabled=robotRoute.IsEnabled=robotButtons.IsEnabled=!live;
  robotMic.Content=live?"结束录音   F8":"按键说话   F8";
  robotHeard.Text=live?"正在听…":"等待指令";
 }
 async Task<D> RobotCall(object payload){
  string data=json.Serialize(payload);
  var output=await Task.Run(()=>{
   var ps=new ProcessStartInfo(At(".venv/Scripts/python.exe"),"-u kuavo/client.py"){
    WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,
    RedirectStandardOutput=true,RedirectStandardInput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8};
   ps.EnvironmentVariables["PYTHONUTF8"]="1";
   using(var p=Process.Start(ps)){
    var text=p.StandardOutput.ReadToEndAsync();var errors=p.StandardError.ReadToEndAsync();
    p.StandardInput.Write(data);p.StandardInput.Close();
    if(!p.WaitForExit(24000)){try{p.Kill();}catch{}throw new Exception("响应超时，请核对现场，勿重复发送。");}
    if(p.ExitCode!=0||String.IsNullOrWhiteSpace(text.Result))throw new Exception("未获取控制程序回执，请核对本机环境和设备状态。");
    errors.Wait();return text.Result;
   }
  });
  return (D)json.DeserializeObject(output);
 }
 void HideRobotDraft(){
  if(draftTimer!=null){draftTimer.Stop();draftTimer=null;}
  draftSteps.Children.Clear();draftSteps.Visibility=Visibility.Collapsed;
 }
 async Task ShowDraft(D response,string op){
  var frames=Rows(response["frames"]).ToArray();
  var summary=Obj(response,"geometry");
  var images=new System.Windows.Media.Imaging.BitmapImage[64];
  var folder=At("runs/kuavo/抬臂核对/高位"+RobotName(op));
  await Task.Run(()=>{
   for(int i=0;i<images.Length;i++){
    var b=new System.Windows.Media.Imaging.BitmapImage();
    b.BeginInit();b.CacheOption=System.Windows.Media.Imaging.BitmapCacheOption.OnLoad;
    b.UriSource=new Uri(Path.Combine(folder,(i*10).ToString("000")+".png"));b.EndInit();b.Freeze();
    images[i]=b;
   }
  });
  if(closing)return;
  HideRobotDraft();
  draftSteps.Visibility=Visibility.Visible;
  var image=new Image{Stretch=Stretch.Uniform,Height=243};
  var holder=new Border{Child=image,Background=C("#738FAB"),CornerRadius=new CornerRadius(8),ClipToBounds=true};
  var stage=T("",18,Blue,true);var stamp=T("",13,Sub,true);
  var slider3=new Slider{Minimum=0,Maximum=63,TickFrequency=1,IsSnapToTickEnabled=true,IsMoveToPointEnabled=true,VerticalAlignment=VerticalAlignment.Center};
  var timer=draftTimer=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromMilliseconds(100)};
  Button toggle=null;
  Action pause=()=>{timer.Stop();toggle.Content=slider3.Value>=63?"重播":"继续";};
  toggle=Do("暂停",()=>{
   if(timer.IsEnabled){pause();return;}
   if(slider3.Value>=63)slider3.Value=0;
   toggle.Content="暂停";timer.Start();
  });
  toggle.Width=68;
  slider3.PreviewMouseLeftButtonDown+=delegate{pause();};
  var poses=new[]{"抬起右臂",op=="highsix"?"比六":"剪刀手","保持手型","张开右手","放下手臂"};
  Action draw=()=>{
   int i=(int)slider3.Value;
   image.Source=images[i];
   stamp.Text=(i/10.0).ToString("0.0")+" / 6.3 秒";
   stage.Text=i==63?"手臂落下":i<14?poses[0]:i<23?poses[1]:i<39?poses[2]:i<48?poses[3]:poses[4];
   if(i==63)pause();
  };
  var dots=Flow();
  for(int i=0;i<frames.Length;i++){
   int idx=Convert.ToInt32(frames[i]["ms"])/100;
   var b=Do(poses[i],()=>{pause();slider3.Value=idx;draw();});
   b.FontSize=12;b.Padding=new Thickness(8,6,8,6);
   dots.Children.Add(b);
  }
  bool clean=RowsEmpty(summary["limits"])&&RowsEmpty(summary["contacts"]);
  var controls=V(Space(Line(stage,stamp),9),Space(T("Kuavo v49   /   3D 关节回放",13,Sub),12),Space(Line(slider3,toggle),8),dots,
   Space(T("手掌上升约 "+(Convert.ToDouble(summary["palm_rise_mm"])/10).ToString("0.0")+" cm    ·    "+S(summary,"frames")+" 个姿态",13,Ink,true),6,8),
   Space(T(clean?"抽样未见关节越限或模型接触":"发现越限或接触，请查看记录",13,clean?Teal:"#A45118"),5),
   T("仅检查模型姿态，未验证平衡和负载，禁止下发。",12,Sub));
  controls.VerticalAlignment=VerticalAlignment.Center;
  draftSteps.Children.Add(Space(Cols(holder,controls),10));
  slider3.ValueChanged+=delegate{draw();};
  timer.Tick+=delegate{if(slider3.Value>=63){pause();return;}slider3.Value+=1;};
  draw();
  await Task.Delay(60);
  if(closing)return;
  draftSteps.BringIntoView();
  if(test){
   slider3.Value=30;await Task.Delay(130);Snap("kuavo-frames-"+op);
   if(image.Source!=images[30])throw new Exception("3D 预演进度不一致");
   slider3.Value=63;
  }else timer.Start();
 }
 static bool RowsEmpty(object entries){return ((object[])entries).Length==0;}
 async Task<byte[]> SynthesizeRobotCue(string words,bool fixedText=true){
  try{return await RobotSpeech(words,()=>!closing&&!cancelRobotCue,notice=>robotReply.Text=notice,fixedText);}
  catch{return null;}
 }
 async Task RobotRequest(string op,byte[] wav,int voiceEpoch=-1){
  bool live=robotReal;
  string address=robotAddress;
  if(voiceEpoch>=0&&!WakeActive(voiceEpoch))return;
  if(test&&live)throw new Exception("测试模式禁止真机请求");
  string host=robotHost;
  cancelRobotCue=false;stageSpeech=null;
  HideRobotDraft();
  wakeDevice.IsEnabled=robotLine.IsEnabled=robotVoice.IsEnabled=robotButtons.IsEnabled=hotspot.IsEnabled=robotRoute.IsEnabled=robotMic.IsEnabled=false;
  robotPower.ToolTip=null;robotState.Text=robotPower.Text=robotGait.Text="—";
  robotReply.Foreground=C(Ink);robotSound.Text="";robotStamp.Text="";
  try{
   if(wav!=null){
    robotReply.Text="正在离线识别…";
    var asr=await RobotListen(wav);
    robotHeard.Text=S(asr,"text")==""?"没有听清":S(asr,"text");
    if(!Yes(asr,"ok")){robotReply.Text=S(asr,"message","没有匹配完整口令，未发送。");return;}
    op=S(asr,"op");
   }else robotHeard.Text=RobotName(op);
   if(closing)return;
   if(live&&IsDraft(op)){
    robotReply.Text="抬臂版只可在本机预演。真机可说「右手比六」或「剪刀手」，仅动手指。";
    return;
   }
   bool confirm=false,motion=op!="status"&&op!="battery"&&op!="gestures";
   bool byVoice=voiceEpoch>=0&&motion&&!IsDraft(op);
   Task<byte[]> pendingCue=null;
   byte[] cue=null;
   string words="",voiceNote="";
   if(byVoice&&read.IsChecked!=true){robotReply.Text="本人音色未就绪，动作已取消。";return;}
   if(motion&&(!test||wakeSimulation)&&read.IsChecked==true){
    bool standard=robotLine.Text.Trim()=="";
    if(standard||await WaitPersonalVoice(()=>!closing&&!cancelRobotCue,notice=>robotReply.Text=notice)){
     words=robotLine.Text.Trim();
     if(words=="")words=S(await RobotCall(new{mode="cue",op}),"spoken");
     if(!live&&words.Length<=33)words="预演，"+words;
     if(closing)return;
     if(byVoice){
      if(!WakeActive(voiceEpoch)||cancelRobotCue)return;
      var questionText=(live?"要":"要预演")+RobotName(op)+"吗？";
      robotReply.Text="准备语音确认…";
      var question=await SynthesizeRobotCue(questionText);
      if(!WakeActive(voiceEpoch)||cancelRobotCue)return;
      if(question==null||question.Length<1000){robotReply.Text="无法播报确认问题，已取消。";return;}
      pendingCue=SynthesizeRobotCue(words,standard);
      confirm=await ConfirmByVoice(voiceEpoch,op,question,questionText);
      if(!confirm)return;
     }else{
      robotReply.Text="正在合成动作台词…";
      cue=await SynthesizeRobotCue(words,standard);
      if(cue==null)voiceNote="台词合成失败，本次无声";
     }
    }else{robotReply.Text="个人音色服务未就绪，未发送动作。请重连或关闭本人音色。";return;}
   }
   if(closing)return;
   if(cancelRobotCue){robotReply.Text="本次操作已取消，没有发送。";return;}
   if(byVoice&&!confirm)return;
   if(live&&motion&&!byVoice){
    robotReply.Text="等待确认";
    string details=IsArm(op)?"手臂会运动，结束时可能带动手指和头部复位。":"只控制右手手指，手型保持至下一次操作。";
    if(MessageBox.Show(w,"执行「"+RobotName(op)+"」？   "+(host=="kuavo-hand-lower"?"直连":"中转")+" "+robotAddress+"\n"+details+"\n"+(cue!=null?"台词    "+words:voiceNote)+"\n\n请确认站稳、双手空置、活动范围清空、无其他任务且有人看守急停。Esc 不能急停。",
        "Kuavo  ·  确认本次动作",MessageBoxButton.YesNo,MessageBoxImage.Warning,MessageBoxResult.No)!=MessageBoxResult.Yes){
     robotReply.Text="本次动作已取消，没有发送。";return;
    }
    confirm=true;
   }
   if(closing||cancelRobotCue||live!=robotReal||address!=robotAddress||host!=robotHost||
      (voiceEpoch>=0&&!WakeActive(voiceEpoch))){robotReply.Text="已取消，未发送。";return;}
   robotReply.Text=live?"正在等待下位机回执…":"正在本机预演…";
   var timer=Stopwatch.StartNew();
   var res=await RobotCall(new{mode=live?"real":"preview",host,address,op,confirm});
   if(closing)return;
   bool ok=Yes(res,"ok");
   string msg=S(res,"message","未获得有效回执。");
   ShowRobotStatus(res);
   robotReply.Text=msg;robotReply.Foreground=C(ok?Teal:"#AA4029");
   robotStamp.Text=Now()+"   ·   "+(live?"真机":"预演")+"   ·   "+timer.ElapsedMilliseconds+" ms";
   robotSound.Text=live?S(res,"hardware","请核对现场状态"):"本机预演，未连接真机";
   if(live&&S(res,"route",host)!=host)robotSound.Text+="    ·    经上位机转接";
   Result((live?"Kuavo 真机 / ":"Kuavo 预演 / ")+RobotName(op),msg,ok);
   var spoken=S(res,"spoken");
   if(motion&&ok){
    if(pendingCue!=null){
     if(await Task.WhenAny(pendingCue,Task.Delay(1600))==pendingCue)cue=await pendingCue;
     if(cue==null)voiceNote="本次台词未就绪";
    }
    if(!cancelRobotCue&&cue!=null&&read.IsChecked==true){
     try{Play(cue,words);ShowStageSpeech(words);robotSound.Text+="    ·    本人音色    "+words;}
     catch{robotSound.Text+="    ·    播放失败，动作回执已保留";}
    }else if(voiceNote!="")robotSound.Text+="    ·    "+voiceNote;
    if(IsDraft(op))await ShowDraft(res,op);
    if(live){
     int wait=op=="wave"?8000:op=="salute"?5000:op=="praise"?6000:2000;
     await Task.Delay(wait);
     if(!closing&&(IsArm(op)||op=="six"||op=="victory"||op=="open")){
      robotReply.Text=RobotName(op)+"已受理，正在只读核对结束姿态…";
      D feedbackResult;
      try{feedbackResult=await RobotCall(new{mode="real",host,address=robotAddress,op="verify_"+op});}
      catch{feedbackResult=new D{{"ok",false},{"message","反馈查询中断。"}};}
      if(closing)return;
      bool matched=Yes(feedbackResult,"ok");
      var finalText=RobotName(op)+"   ·   "+S(feedbackResult,"message","无法取得关节反馈。")+
       (matched?(op=="six"||op=="victory"?" 复位请另选「张开右手」。":""):" 请勿重复发送。");
      robotReply.Text=finalText;robotReply.Foreground=C(matched?Teal:"#AA4029");
      ShowRobotStatus(feedbackResult);
      robotSound.Text="结束姿态复查    "+Now()+"    ·    "+(matched?"反馈匹配，实际动作以现场为准":"未确认，请检查现场");
      Result("Kuavo 姿态复查 / "+RobotName(op),finalText,matched);
     }
    }
   }else if((!test||wakeSimulation)&&!cancelRobotCue&&read.IsChecked==true){
    if(motion&&!ok)spoken="动作没有确认成功，请查看回执，先别重复发送。";
    if(spoken=="")spoken=ok?"查询完成。":"没有收到可靠的机器人反馈，请检查连接。";
    try{
      robotSound.Text="正在用本人音色合成回复…";
      var audio=await RobotSpeech(spoken,()=>!closing&&!cancelRobotCue,t=>robotSound.Text=t);
      if(audio==null){robotSound.Text=cancelRobotCue?"已取消语音播报":"个人音色未就绪，请在模型与测试中重连。";return;}
      if(!closing&&!cancelRobotCue&&read.IsChecked==true){
       Play(audio,spoken,null,null,null,true);ShowStageSpeech(spoken);
       robotSound.Text="本人音色播报";
      }
     }
     catch{robotSound.Text+="    ·    合成失败，请查看文字回执";Say("机器人回执已保留，语音合成失败。",true);}
   }
  }catch(Exception e){robotReply.Text=e.Message;robotReply.Foreground=C("#AA4029");throw;}
  finally{WakeInputs(wakeOn);}
 }
 async Task RobotTest(){
  F<TextBlock>("Health").Text="本机预演测试";
  Go(9);await Task.Delay(180);Snap("kuavo-start");
  await OpenStartup();
  await Work(RobotInspect);
  if(!robotHeard.Text.Contains("本机"))throw new Exception("只读检查失败");
  foreach(string op in new[]{"status","battery","wave","gestures","salute","praise","like","open","fist","six","victory","highsix","highv"}){
   await Work(()=>RobotRequest(op,null));
   if(!robotReply.Text.Contains("预演"))throw new Exception(robotReply.Text);
   if(op=="battery"&&!robotPower.Text.Contains("78%"))throw new Exception("电量预演错误");
   Snap("kuavo-"+op);
   string path=At("runs/kuavo/"+op+".wav");
   if(File.Exists(path)){
    await Work(()=>RobotRequest(null,File.ReadAllBytes(path)));
    if(!robotReply.Text.Contains("预演")||!robotReply.Text.Contains(RobotName(op))&&robotHeard.Text!=RobotName(op))throw new Exception("语音输入测试失败 "+op+" "+robotHeard.Text+" "+robotReply.Text);
    Snap("kuavo-mic-"+op);
   }
  }
  F<ScrollViewer>("Scroll").ScrollToHome();robotRoute.SelectedIndex=1;await Task.Delay(130);Snap("kuavo-hotspot");
  if(draftRow.Visibility!=Visibility.Collapsed)throw new Exception("真机界面不应显示草案");
  if(robotPower.Text!="—"||robotReply.Text.Contains("预演"))throw new Exception("预演状态残留");
  robotRoute.SelectedIndex=0;
  F<ScrollViewer>("Scroll").ScrollToHome();w.Width=960;w.Height=660;await Task.Delay(180);Snap("kuavo-small");
  Go(0);await Task.Delay(80);Snap("kuavo-home");w.Width=1280;w.Height=820;Go(2);await Task.Delay(180);Snap("pair-latency");Go(6);await Task.Delay(150);Snap("noise-tests");
  SessionTotals(new System.Collections.Generic.List<D>{
    new D{{"ok",true},{"first_ms",3000},{"interrupted",false}},
    new D{{"ok",true},{"first_ms",3001},{"interrupted",false}},
    new D{{"ok",false},{"command","开始展示"}},
    new D{{"ok",false},{"command",""}},
    new D{{"ok",true},{"first_ms",500},{"interrupted",true}}
  });
  if(!liveSummary.Text.Contains("1 / 5"))throw new Exception("本次统计测试失败");
 }
}
