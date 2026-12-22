using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Threading.Tasks;

sealed partial class Desk {
 bool stageOn;
 System.Diagnostics.Stopwatch stageConfirm;
 WindowState priorState;
 WindowStyle priorStyle;
 ResizeMode priorResize;
 IInputElement priorFocus;
 string stageSpeech,stageReceipt;
 SignalRibbon ribbon;
 void InitStage(){
  ribbon=new SignalRibbon();
  F<Grid>("StageWave").Children.Add(ribbon);
  F<Button>("StageLink").Click+=delegate{SetStage(true);};
  F<Button>("StageExit").Click+=delegate{SetStage(false);};
  F<Button>("StageWake").Click+=delegate{Run(ToggleWake);RefreshStage();};
  F<Button>("StageRecord").Click+=delegate{Run(ToggleRecord);RefreshStage();};
 }
 void SetStage(bool show){
  if(stageOn==show||page!=9)return;
  stageOn=show;
  if(show){
   priorState=w.WindowState;priorStyle=w.WindowStyle;priorResize=w.ResizeMode;priorFocus=Keyboard.FocusedElement;
   if(!test){
    w.WindowState=WindowState.Normal;
    w.WindowStyle=WindowStyle.None;w.ResizeMode=ResizeMode.NoResize;
    w.WindowState=WindowState.Maximized;
   }
   F<Grid>("ConsoleView").Visibility=Visibility.Collapsed;
   F<Grid>("Stage").Visibility=Visibility.Visible;
   F<Grid>("Stage").Focus();
   RefreshStage();
  }else{
   F<Grid>("Stage").Visibility=Visibility.Collapsed;
   F<Grid>("ConsoleView").Visibility=Visibility.Visible;
   if(!test){
    w.WindowState=WindowState.Normal;
    w.WindowStyle=priorStyle;w.ResizeMode=priorResize;
    w.WindowState=priorState;
   }
   Keyboard.Focus(priorFocus??F<Button>("StageLink"));
  }
 }
 void ShowStageSpeech(string words){
  stageSpeech=words;stageReceipt=robotReply.Text;
  if(stageOn)RefreshStage();
 }
 void RefreshStage(){
  if(!stageOn)return;
  bool playing=media!=null||feedback!=null;
  bool recording=rec!=null;
  bool waiting=stageConfirm!=null&&wakeOn;
  bool idle=robotHeard.Text=="等待指令"&&!working;
  bool warning=!recording&&!waiting&&robotReply.Foreground.ToString()=="#FFAA4029";
  string detail="",heard=robotHeard.Text,answer=robotReply.Text;
  bool spoken=stageSpeech!=null&&stageReceipt==answer&&!warning;
  string status=recording?"正在录音":playing?(paused?"已暂停":"正在播报"):waiting?"等待确认":working?"正在处理":wakeOn?"唤醒已开启":"唤醒已关闭";
  if(recording){
   heard="语音输入";answer="请说指令";detail="按 F8 结束录音";
  }else if(waiting){
   int seconds=5-(int)stageConfirm.Elapsed.TotalSeconds;
   answer=seconds>0?"请说「确认」或「取消」":"正在核对回答";
   detail=seconds>0?"剩余 "+seconds+" 秒":"";
  }else if(playing&&spoken){
   answer=stageSpeech;
   if(stageReceipt!=answer)detail=stageReceipt;
  }else if(wakeTitle.Text=="唤醒已暂停"&&!working){
   warning=true;answer="唤醒已暂停";detail=wakeHint.Text;
  }else if(idle){
   heard="";answer=wakeOn?"请喊「夸父」":"夸父";
   detail=wakeOn?"听到「我在」后说指令":"开启唤醒后，喊我的名字";
  }else if(spoken&&answer!=stageSpeech){
   detail=answer;answer=stageSpeech;
  }
  if(wakeOn&&!working&&!playing&&!waiting){
   if(wakeTitle.Text=="我在，请说一条指令"){
    status="正在听指令";detail="请说指令";
   }else if(wakeTitle.Text.StartsWith("正在听唤醒词")){
    status="正在听「夸父」";
    if(wakeHint.Text.StartsWith("听到声音了"))detail="请单独喊「夸父」";
   }else if(wakeTitle.Text.Contains("我在")&&robotHeard.Text=="夸父"){
    status="准备听指令";
   }else{
    status="正在准备";
    if(idle)answer=wakeTitle.Text;
   }
  }
  if(!playing&&!waiting&&!recording&&(robotSound.Text.Contains("失败")||robotSound.Text.Contains("未就绪")))detail=robotSound.Text;
  if(warning)status="请检查";
  if(!robotReal&&detail.StartsWith("预演  ·  "))detail=detail.Substring("预演  ·  ".Length);
  if(!robotReal&&detail.StartsWith(heard+"  /  "))detail=detail.Substring(heard.Length+5);
  if(answer.TrimEnd('。').EndsWith(detail.TrimEnd('。'))&&detail!="")detail="";
  var route=F<TextBlock>("StageRoute");route.Text=robotReal?"真机模式":"本机预演";
  route.Foreground=C(robotReal?"#FFC880":"#97C3FF");
  F<TextBlock>("StageHeard").Text=heard;
  var output=F<TextBlock>("StageAnswer");output.Text=answer;
  output.Foreground=C(warning?"#FFBB92":"#F5FAFF");
  output.FontSize=answer.Length<=8?38:answer.Length<=15?31:answer.Length<=36?26:21;
  F<TextBlock>("StageDetail").Text=detail;
  F<TextBlock>("StageStatus").Text=status;
  F<System.Windows.Shapes.Ellipse>("StageDot").Fill=C(warning?"#FFAD7A":waiting?"#FFCA7C":playing||recording||wakeOn?"#54E2D2":"#8FA5C8");
  var listen=F<Button>("StageWake");
  listen.Content=wakeOn?"关闭唤醒":"开启唤醒";
  listen.IsEnabled=wakeOn||(!working&&!recording);
  listen.Background=C(wakeOn?"#203756":"#3865E8");
  var manual=F<Button>("StageRecord");
  manual.Visibility=wakeOn?Visibility.Collapsed:Visibility.Visible;
  manual.IsEnabled=!working;
  manual.Content=recording?"结束录音   F8":"按键说话   F8";
  F<TextBlock>("StageKey").Text=wakeOn?"Esc   退出并关闭唤醒":recording?"Esc   退出并取消录音":working?"Esc   返回控制台":"Esc   退出全屏";
  ribbon.Update(playing&&!paused,wakeOn||recording,wakeLevel.Value/100.0,waiting);
 }
 // A low-density mesh keeps the display lightweight while GPU synthesis runs.
 sealed class SignalRibbon:FrameworkElement {
  readonly Pen[] lines=new Pen[45];
  double phase,level=0.35,target=.44,speed=.18;
  readonly System.Windows.Threading.DispatcherTimer frames=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromMilliseconds(33)};
  public SignalRibbon(){
   frames.Tick+=delegate{
    phase+=speed*.033;
    level+=.16*(target-level);
    InvalidateVisual();
   };
   IsVisibleChanged+=delegate{frames.IsEnabled=IsVisible;};
   for(int i=0;i<lines.Length;i++){
    var brush=new LinearGradientBrush();
    brush.StartPoint=new Point(0,0);brush.EndPoint=new Point(1,0);
    brush.GradientStops.Add(new GradientStop(Color.FromArgb(0,42,110,244),0));
    brush.GradientStops.Add(new GradientStop(Color.FromRgb(66,112,255),.25));
    brush.GradientStops.Add(new GradientStop(Color.FromRgb(89,240,244),.47));
    brush.GradientStops.Add(new GradientStop(Color.FromRgb(122,149,255),.65));
    brush.GradientStops.Add(new GradientStop(Color.FromRgb(157,112,255),.78));
    brush.GradientStops.Add(new GradientStop(Color.FromArgb(0,129,105,248),1));
    bool edge=i==0||i==44||i==22;
    brush.Opacity=edge ? .92:.23;
    lines[i]=new Pen(brush,edge?1.6:1);lines[i].Freeze();
   }
  }
  public void Update(bool speech,bool listening,double mic,bool confirm){
   target=speech ? .94:confirm ? .66:listening ? .5+mic*.55:.44;
   speed=speech?1.8:listening ? .85:.28;
  }
  protected override void OnRender(DrawingContext dc){
   double h=ActualHeight*.5,amplitude=h*(.38+.55*level);
   for(int i=0;i<lines.Length;i++){
    double t=(i-22)/22.0;
    var geo=new StreamGeometry();
    using(var path=geo.Open()){
     path.BeginFigure(new Point(0,h),false,false);
     for(int j=1;j<=240;j++){
      double x=j/240.0,s=x-.5,z=s*23;
      double shape=Math.Exp(-18*s*s);
      double y=.68*Math.Sin(z+phase+1.65*t)+.27*Math.Sin(z*1.47-phase*.7-t*2.3)+t*.2;
      path.LineTo(new Point(x*ActualWidth,h+amplitude*shape*y),true,false);
     }
    }
    geo.Freeze();dc.DrawGeometry(null,lines[i],geo);
   }
  }
 }
 async Task TestStage(){
  if(!test)throw new InvalidOperationException();
  Go(9);
  await Task.Delay(120);
  Snap("stage-console");
  SetStage(true);
  if(robotReal||wakeOn||!stageOn)throw new Exception("全屏不应变更控制状态");
  Snap("stage-idle");
  robotHeard.Text="查询机器人状态";
  robotReply.Text="预演  ·  控制器已启动，硬件就绪，原地站立模式。";
  ShowStageSpeech("预演，控制器已启动，硬件就绪。");
  Snap("stage-status");
  if(F<TextBlock>("StageAnswer").Text!=stageSpeech)throw new Exception("未显示语音回答");
  robotReply.Text="连接中断，动作结果未知，请现场核实，勿重复发送。";
  robotReply.Foreground=C("#AA4029");
  Snap("stage-warning");
  if(F<TextBlock>("StageAnswer").Text!=robotReply.Text)throw new Exception("未显示异常");
  SetStage(false);
  if(stageOn||page!=9||robotReal||!F<Grid>("ConsoleView").IsVisible)throw new Exception("退出全屏失败");
 }
}
