using System;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Threading.Tasks;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using D=System.Collections.Generic.Dictionary<string,object>;

sealed partial class Desk {
 string outstandingStep="";
 async Task OpenStartup(){
  if(test&&robotReal)throw new InvalidOperationException("自测禁止连接真机");
  StopWake();WakeInputs(false);HideRobotDraft();
  var session=new StartupSession(this);
  session.Show();
  if(session.failure!=null)throw session.failure;
  await Task.CompletedTask;
 }
 sealed class StartupSession {
  readonly Desk d;
  readonly bool live;
  readonly string host,address;
  Window pane;
  Button refresh,advance,close;
  TextBlock phase,detail,stamp;
  Border[] steps;
  string next="",simulation="unlaunch";
  string simulatedPending="";
  string Pending {
   get{return live?d.outstandingStep:simulatedPending;}
   set{if(live)d.outstandingStep=value;else simulatedPending=value;}
  }
  bool active=true,busy=false,sending=false,loaded=false;
  public Exception failure;
  public StartupSession(Desk owner){
   d=owner;live=d.robotReal;host=d.robotHost;address=d.robotAddress;
  }
  public void Show(){
   pane=new Window{Owner=d.w,Title="Kuavo  ·  启动与站立",Width=628,SizeToContent=SizeToContent.Height,
    MaxHeight=SystemParameters.WorkArea.Height*.92,WindowStartupLocation=WindowStartupLocation.CenterOwner,
    FontFamily=d.w.FontFamily,Background=C("#F4F7FC"),ResizeMode=ResizeMode.NoResize};
   if(d.test){pane.WindowStartupLocation=WindowStartupLocation.Manual;pane.Left=-16000;pane.Top=-16000;pane.ShowInTaskbar=false;}
   var route=live?(address!=""?address:host):"离线模拟";
   var title=Line(d.T(live?"Kuavo 4 Pro   ·   真机":"Kuavo 4 Pro   ·   本机预演",18,live?"#A45118":Blue,true),d.T(route,12,Sub));
   steps=new Border[3];
   string[] labels={"01    启动控制器","02    起立准备","03    核对站立"};
   for(int i=0;i<3;i++){
    var t=d.T(labels[i],14,Sub,true);t.HorizontalAlignment=HorizontalAlignment.Center;
    steps[i]=new Border{Child=t,CornerRadius=new CornerRadius(8),Height=38,Background=C("#E7EDF7")};
   }
   phase=d.T("正在读取状态…",18,Ink,true);stamp=d.T("",12,Sub);
   detail=d.T("",14,Sub);
   refresh=d.B("刷新状态",()=>Run(false));
   advance=d.B("启动控制器",()=>Run(true),true);advance.Width=158;advance.Margin=new Thickness(0);
   close=d.Do("关闭",()=>pane.Close());close.Margin=new Thickness(0);refresh.Margin=new Thickness(0,0,8,0);
   foreach(var button in new[]{close,refresh,advance}){
    button.Style=(Style)d.w.FindResource(typeof(Button));button.Height=39;
   }
   advance.IsEnabled=false;
   var controls=Line(close,refresh,advance);close.HorizontalAlignment=HorizontalAlignment.Left;
   var card=d.RobotCard(Space(Line(phase,stamp),8),Space(detail,3));
   var body=V(Space(title,18),Space(Cols(steps),14),card,
    Space(d.T(live?"关闭窗口不会停止机器人。紧急情况请使用现场硬件急停。":"预演全程不连接机器人。",13,live?"#97511D":Sub),16),controls);
   body.Margin=new Thickness(22);
   pane.Content=new ScrollViewer{Content=body,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled};
   pane.Closing+=(s,e)=>{if(sending){e.Cancel=true;return;}active=false;};
   pane.ContentRendered+=async delegate{
    if(loaded)return;loaded=true;
    try{
     await Run(false);
     if(d.test)await SelfTest();
    }catch(Exception e){failure=e;if(active)pane.Close();}
   };
   pane.ShowDialog();
  }
  void Buttons(){
   refresh.IsEnabled=!busy;close.IsEnabled=!sending;
   advance.IsEnabled=!busy&&next!="";
  }
  void Render(D r){
   string state=S(r,"phase");
   next=Yes(r,"ok")?S(r,"step"):"";
   if(next!="boot_enable"&&next!="boot_stand")next="";
   bool standing=Yes(r,"standing")&&Yes(r,"ok");
   if(standing||next=="boot_stand"&&Pending=="boot_enable")Pending="";
   if(Pending!="")next="";
   int index=standing?2:state=="ready_stance"?1:state=="unlaunch"||state=="initing"?0:-1;
   for(int i=0;i<3;i++){
    steps[i].Background=C(i==index?Blue:i<index?"#DDF4ED":"#E7EDF7");
    ((TextBlock)steps[i].Child).Foreground=C(i==index?"#FFFFFF":i<index?Teal:Sub);
   }
   bool start=next=="boot_enable";
   advance.Visibility=next==""?Visibility.Collapsed:Visibility.Visible;
   advance.Content=(live?"":"模拟")+(start?"启动控制器":"执行站立");
   phase.Text=standing?"站立信号已就绪":S(r,"state","状态未确认");
   phase.Foreground=C(standing?Teal:Yes(r,"ok")?Ink:"#A45118");
   stamp.Text=Now();
   detail.Text=start?"现场准备就绪后启动。电机将使能，四肢可能动作。":next=="boot_stand"?"缩腿稳定、吊架调到起立位置后再站立。":S(r,"message","请重新读取状态");
   if(Pending!=""&&!standing){
    if(Pending=="boot_stand"&&state=="ready_stance"){
     phase.Text="正在等待站立反馈";detail.Text="等待控制器、硬件和步态信号更新";
    }else detail.Text="已尝试"+(Pending=="boot_enable"?"启动":"站立")+"，勿重复发送。"+S(r,"message");
   }
   if(standing)detail.Text="硬件就绪  ·  原地站立。请现场确认双脚着地、身体站稳。";
   d.ShowRobotStatus(r);
   d.robotHeard.Text="启动与站立";d.robotReply.Text=phase.Text;
   d.robotReply.Foreground=phase.Foreground;d.robotStamp.Text=stamp.Text;
   d.robotSound.Text=(live?"真机":"本机预演")+"   ·   "+detail.Text;
   Buttons();
  }
  async Task<D> Read(){
   if(!live){
    await Task.Delay(140);
    var stage=simulation;
    if(stage=="initing")simulation="ready_stance";
    if(stage=="ready_stance"&&Pending=="boot_stand")simulation="sync";
    if(stage=="sync"){
     simulation="launched";
     return new D{{"ok",false},{"phase","launched"},{"transition",true},{"message","等待硬件与步态信号同步"}};
    }
    bool done=stage=="launched";
    return new D{{"ok",true},{"phase",stage},{"standing",done},{"step",stage=="unlaunch"?"boot_enable":stage=="ready_stance"?"boot_stand":""},
     {"state",done?"控制器已启动":stage=="unlaunch"?"控制器未启动":stage=="initing"?"初始化中":"等待站立"},
     {"message",stage=="initing"?"等待缩腿":"本机预演"},{"gait",done?"原地站立":"—"}};
   }
   if(d.test||!active)throw new InvalidOperationException();
   return await d.RobotCall(new{mode="startup",host,address,op="boot_check"});
  }
  async Task Run(bool execute){
   if(!active||busy||execute&&!advance.IsEnabled)return;
   string step=next;busy=true;sending=execute;Buttons();
   try{
    if(execute){
     if(step!="boot_enable"&&step!="boot_stand")return;
     bool start=step=="boot_enable";
     string label=start?"启动控制器":"执行站立";
     advance.Visibility=Visibility.Collapsed;
     next="";phase.Text=label+"…";detail.Text="正在重新核对状态";
     if(live){
      if(d.test||d.closing||d.outstandingStep!=""||d.robotHost!=host||d.robotAddress!=address||!d.robotReal)return;
      d.outstandingStep=step;
      var reply=await d.RobotCall(new{mode="startup",host,address,op=step,confirm=true,expected=start?"unlaunch":"ready_stance"});
      bool accepted=Yes(reply,"ok")&&Yes(reply,"accepted");
      d.Result("Kuavo 真机 / "+label,S(reply,"message"),accepted);
      if(!accepted){
       if(Yes(reply,"notSent"))d.outstandingStep="";
       Render(reply);return;
      }
     }else{Pending=step;simulation=start?"initing":"ready_stance";}
     sending=false;Buttons();
     detail.Text="等待状态反馈，仅执行只读查询";
    }
    for(int i=0;i<(execute?12:1);i++){
     if(i>0)await Task.Delay(live?2000:350);
     if(!active||d.closing)return;
     D current=await Read();
     if(!active||d.closing)return;
     Render(current);
     if(!execute||(!Yes(current,"ok")&&!Yes(current,"transition"))||Yes(current,"standing")||next!=""||S(current,"phase")=="calibrate")break;
     if(i==11)detail.Text="尚未确认状态变化。请核查现场，仅刷新状态。";
    }
   }catch(Exception e){
    if(active)Render(new D{{"message",e.Message}});
   }finally{busy=sending=false;if(active)Buttons();}
  }
  async Task SelfTest(){
   if(live)throw new Exception("自测只允许预演");
   for(int i=0;i<3;i++){
    string expected=i==0?"boot_enable":i==1?"boot_stand":"";
    if(next!=expected||advance.IsEnabled!=(i<2))throw new Exception("启动顺序或按钮状态异常");
    pane.UpdateLayout();
    var bmp=new RenderTargetBitmap((int)pane.ActualWidth,(int)pane.ActualHeight,96,96,PixelFormats.Pbgra32);
    bmp.Render(pane);var enc=new PngBitmapEncoder();enc.Frames.Add(BitmapFrame.Create(bmp));
    using(var f=File.Create(Path.Combine(Log,"kuavo-startup-"+i+".png")))enc.Save(f);
    if(i==2)break;
    await Run(true);
   }
   if(phase.Text!="站立信号已就绪")throw new Exception("站立预演失败");
   pane.Close();
  }
 }
}

