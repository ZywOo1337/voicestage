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

 TextBlock guide,instruction,modeTag,voiceStep,deviceStep,soundStep,voiceMeta,deviceMeta,soundMeta,latency,voiceTitle,deviceTitle,voiceHint;
 Button link,allCmd,alt;
 ProgressBar meter;
 Border strip,speech,receipts;
 StackPanel voiceOptions;
 Border[] deviceCards;
 bool compact;
 int promptId=-1;
 bool demo {get{return preview!=null&&preview.IsChecked==true;}}
 bool hasInput {get{return S(state,"model").Contains("已微调");}}
 bool hasPair {get{return Online("pad")||Online("phone");}}
 StackPanel VoiceHome(){
  read=new CheckBox{Content="本人音色播报",Foreground=C(Ink),IsChecked=true,VerticalAlignment=VerticalAlignment.Center,Margin=new Thickness(0,0,0,2)};
  preview=new CheckBox{Content="本机预演",Foreground=C(Ink),VerticalAlignment=VerticalAlignment.Center,Margin=new Thickness(0,0,0,2)};
  preview.Checked+=ModeChanged;preview.Unchecked+=ModeChanged;
  modeTag=T("真机",13,Blue,true);
  instruction=T("",14,Sub);
  link=Do("连接设备",()=>Go(2),true);link.Margin=new Thickness(0);
  alt=Do("先试一下",()=>preview.IsChecked=!demo);alt.Margin=new Thickness(0,0,10,0);
  strip=Card(Line(V(Space(modeTag,4),instruction),alt,link));
  strip.Padding=new Thickness(18,12,18,12);
  deviceCards=new Border[2];
  for(int i=0;i<2;i++){
   var sym=T(i==0?"\uE8EA":"\uE70A",21,Blue);
   sym.FontFamily=new FontFamily("Segoe MDL2 Assets");
   var wrap=new Border{Child=sym,Background=C("#EDF2FF"),Padding=new Thickness(10),CornerRadius=new CornerRadius(10),VerticalAlignment=VerticalAlignment.Center,Margin=new Thickness(0,0,14,0)};
   devices[i]=T("",14,Sub);
   var cell=new DockPanel();
   cell.Children.Add(wrap);cell.Children.Add(V(Space(T(i==0?"iPhone    手机计时":"iPad    平板课件",16,Ink,true),5),devices[i]));
   deviceCards[i]=Card(cell);deviceCards[i].Padding=new Thickness(19,16,19,16);
  }
  guide=T("",24,Ink,true);voiceHint=T("",14,Sub);voiceTitle=T("语音输入",15,Blue,true);
  record=B("开始说话    F8",ToggleRecord,true);record.Margin=new Thickness(0,0,0,8);
  record.Width=176;record.Height=54;record.FontSize=17;
  allCmd=Do("查看全部 24 条口令",()=>Go(1));allCmd.Width=176;allCmd.Margin=new Thickness(0);
  meter=new ProgressBar{Visibility=Visibility.Collapsed,Height=5,Maximum=15,Foreground=C("#B73C39"),Margin=new Thickness(0,7,35,0)};
  speech=Card(Line(V(Space(voiceTitle,7),Space(guide,7),voiceHint,meter),V(record,allCmd)));
  speech.Background=new LinearGradientBrush((Color)ColorConverter.ConvertFromString("#F7FAFF"),(Color)ColorConverter.ConvertFromString("#E5EDFF"),8);
  speech.BorderBrush=C("#D1DEF7");speech.Padding=new Thickness(22,20,22,20);
  voiceStep=T("",17,Ink,true);deviceStep=T("",17,Ink,true);soundStep=T("",17,Ink,true);
  voiceMeta=T("",13,Sub);deviceMeta=T("",13,Sub);soundMeta=T("",13,Sub);
  latency=T("",14,Sub,true);deviceTitle=T("本次结果",17,Ink,true);
  receipts=Card(Space(Line(deviceTitle,latency),16),
    Cols(StepCell("01    识别指令",voiceStep,voiceMeta),StepCell("02    设备返回",deviceStep,deviceMeta),StepCell("03    合成播报",soundStep,soundMeta)));
  voiceOptions=V(Line(T("跨设备语音助手",18,Ink,true),Do("Kuavo 机器人",()=>Go(9)),new Border{Width=12},Space(read,0),new Border{Width=23},preview));
  voiceOptions.Margin=new Thickness(0,0,0,13);
  w.SizeChanged+=delegate{FitHome();};
  ResetFlow();
  return V(voiceOptions,strip,Cols(deviceCards),speech,receipts);
 }
 Border StepCell(string label,TextBlock main,TextBlock detail){
  return new Border{Child=V(Space(T(label,14,Blue,true),10),Space(main,9),detail),Background=C("#F5F7FB"),Padding=new Thickness(14,14,14,15),CornerRadius=new CornerRadius(9)};
 }
 void FitHome(){
  compact=w.ActualHeight<740;
  strip.Padding=new Thickness(18,compact?7:12,18,compact?7:12);
  speech.Padding=new Thickness(20,compact?10:20,20,compact?10:20);
  foreach(var b in deviceCards)b.Padding=new Thickness(18,compact?8:16,18,compact?8:16);
  receipts.Padding=new Thickness(18,compact?10:18,18,compact?10:16);
  strip.Margin=speech.Margin=receipts.Margin=voiceOptions.Margin=new Thickness(0,0,0,compact?8:14);
  guide.FontSize=compact?21:25;
  record.Height=compact?43:54;
  foreach(var b in nav)b.Padding=new Thickness(15,compact?7:10,15,compact?7:10);
 }
 void ResetFlow(){
  deviceStep.Foreground=C(Ink);voiceStep.Text="等待语音";deviceStep.Text="等待指令";soundStep.Text="等待结果";
  voiceMeta.Text="Whisper Tiny · 个人微调";deviceMeta.Text=demo?"仅模拟设备状态":"收到回执后更新";soundMeta.Text="Qwen3-TTS · 个人微调";
  deviceTitle.Text=demo?"预演结果":"本次结果";latency.Text="录音结束至起播    —";
  latency.Foreground=C(Sub);
 }
 void ModeChanged(object sender,RoutedEventArgs e){
  StopAudio();slide=-1;rest=false;mode="准备计时";limit=180;left=180;clock.Reset();if(!demo)promptId=-1;
  receipt.Text=demo?"本机预演中，手动操作也只影响预演。":"当前会发送到真实设备。";
  ResetFlow();Update(state);
  Say(demo?"已进入本机预演，手机和平板不会收到指令。":"已退出预演。");
 }
 void RefreshVoice(){
  if(guide==null)return;
  bool ready=hasPair||demo;
  modeTag.Text=demo?"本机预演    ·    仅模拟设备":hasPair?"真机控制    ·    "+(Online("pad")&&Online("phone")?"已连接 2 台设备":"已连接 1 台设备"):"连接手机或平板";
  #if LOOPBACK_TEST
  modeTag.Text="本机隔离联调    ·    模拟双终端";
#endif
  modeTag.Foreground=C(demo?"#94520A":hasPair?Teal:Blue);
  instruction.Text=demo?"在电脑上练习口令，不会控制真机。":!hasPair?"打开配对码，用手机或平板扫码。也可以先在电脑上预演。":Online("pad")&&Online("phone")?"可以分别控制手机和平板，也能用一句话让两台设备同时执行。":"现在可以控制已连接的设备。双端联动需要同时连接手机和平板。";
  link.Content=hasPair?"管理连接":"打开配对码";
  link.IsEnabled=alt.IsEnabled=!working&&rec==null;
  alt.Content=demo?"退出预演":"本机预演";
  alt.Visibility=hasPair&&!demo?Visibility.Collapsed:Visibility.Visible;
  preview.Visibility=alt.Visibility==Visibility.Visible?Visibility.Collapsed:Visibility.Visible;
  if(demo)UpdateDemo();
  link.Background=C(ready?"#EDF2FB":Blue);link.Foreground=ready?C(Ink):Brushes.White;
  bool live=rec!=null&&page==0;
  meter.Visibility=live?Visibility.Visible:Visibility.Collapsed;
  if(!live)meter.Value=0;
  read.IsEnabled=rec==null&&!working;
  record.IsEnabled=live||(!working&&hasInput&&ready);
  allCmd.IsEnabled=!working&&rec==null;
  record.Background=C(live?"#B73C39":Blue);
  record.Content=live?"结束并发送    F8":working&&page==0?"正在处理…":"开始说话    F8";
  string suggested=promptId>=0?cmd[promptId]:NextCommand();
  voiceTitle.Text=live?"正在录音":ready?(voiceStep.Text=="等待语音"?"试着说":"下一句可以说"):"口令示例";
  guide.Text="「"+suggested+"」";
  voiceHint.Text=live?"说完再按 F8 发送，按 Esc 取消。":!hasInput?"等待个人识别模型就绪。":!ready?(suggested==cmd[20]?"平板打开课件，手机同步开始倒计时。":"先连接目标设备，或点击「本机预演」。"):"按 F8 开始说话，说完再按一次 F8。";
 }
 string NextCommand(){
  bool pad=demo||Online("pad"),phone=demo||Online("phone");
  var states=Obj(state,"states");
  string timer=demo?TimerState():S(states,"phone"),deck=demo?PadState():S(states,"pad");
  if(!pad&&!phone)return cmd[20];
  bool open=deck.Contains("页"),running=timer.Contains("计时中");
  if(phone&&timer.Contains("暂停"))return cmd[pad&&open?22:12];
  if(open&&pad){
   if(deck.Contains("休息"))return cmd[phone?22:5];
   if(deck.Contains("第1页"))return cmd[1];
   if(deck.Contains("第2页"))return cmd[7];
   if(deck.Contains("第3页")&&phone&&running&&voiceStep.Text!=cmd[14])return cmd[14];
   if(deck.Contains("第6页"))return cmd[phone?23:9];
   return cmd[8];
  }
  if(running&&phone)return cmd[voiceStep.Text==cmd[14]?11:14];
  return cmd[pad&&phone?20:phone?10:0];
 }
 async Task Shortcut(){
  if(page==9){await ToggleRecord();return;}
  if(page==8){await Listen();return;}
  if(page!=4&&page!=0)Go(0);
  if(page==0||page==4)await ToggleRecord();
 }
 async Task VoiceRequest(byte[] wav,Stopwatch watch){
  ResetFlow();voiceStep.Text="正在识别…";
  try{
   // Previews never create a real command task or send a device message.
   var r=await Api(demo?"asr?practice=1":"asr",wav);int id=Convert.ToInt32(r["id"]);
   voiceMeta.Text=S(r,"asr_ms")+" ms    ·    个人模型";
   if(id<0){
    voiceStep.Text=string.IsNullOrWhiteSpace(S(r,"text"))?"未听清":S(r,"text");deviceStep.Text="未发送";soundStep.Text="未播报";
    Say(S(r,"branch")=="stationary"?"只检测到平稳背景声，请靠近麦克风再说一次。":"未匹配口令，请按指令清单中的原话再说一次。",true);return;
   }
   voiceStep.Text=cmd[id];
   if(S(r,"branch")=="filtered")voiceMeta.Text+="    ·    低频降噪";
   if(S(r,"match")=="homophone")voiceMeta.Text+="    原文「"+S(r,"text")+"」";
   deviceStep.Text=demo?"正在预演…":"等待回执…";
   promptId=-1;
   await Send(id,S(r,"task"),false,watch);
  }catch(Exception){
   if(voiceStep.Text=="正在识别…")voiceStep.Text="识别失败";
   if(deviceStep.Text=="等待回执…"||deviceStep.Text=="正在预演…")deviceStep.Text="未收到结果";
   if(soundStep.Text=="正在合成…")soundStep.Text="合成失败";
   latency.Text="未完成";throw;
  }
 }
 void ShowReply(D r){
  bool ok=Yes(r,"ok");
  deviceStep.Text=S(r,"text");
  deviceMeta.Text=demo?"本机预演，未发往真机":ok?"设备已确认":"执行未完成";
  deviceStep.Foreground=C(ok?Ink:"#A23A31");
  if(!demo&&r.ContainsKey("replies")){
   var times=Rows(r["replies"]).Select(a=>(S(a,"device")=="pad"?"平板 ":"手机 ")+S(a,"ms")+" ms").ToArray();
   if(times.Length>0)deviceMeta.Text=string.Join("   ",times);
  }
  bool enabled=read.IsChecked==true&&Yes(state,"vits");
  soundStep.Text=enabled?"正在合成…":read.IsChecked==true?"模型未就绪":"已关闭播报";
  soundMeta.Text=enabled?S(r,"style")+"    ·    "+(demo||brief.IsChecked!=true?"实时合成":"短句模式"):"";
  if(!enabled)latency.Text="未起播";
 }
 void FirstAudio(long ms){
  latency.Text=(demo?"预演   ":"")+"录音结束至起播    "+(ms/1000.0).ToString("0.000")+" 秒"+(ms>3000?"    超过 3 秒":"");
  latency.Foreground=C(ms>3000?"#B6402D":Teal);
 }
}

