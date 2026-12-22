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

[assembly: System.Reflection.AssemblyVersion("3.4.0.0")]
[assembly: System.Reflection.AssemblyTitle("声境 VoiceStage")]
[assembly: System.Reflection.AssemblyProduct("声境")]
sealed partial class Desk {
 static string Root=AppDomain.CurrentDomain.BaseDirectory;
 static string At(string name){return Path.Combine(Root,name);}
 static string Data=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"VoiceStage","Native");
#if LOOPBACK_TEST
 static string Log=Environment.GetEnvironmentVariable("VOICE_TEST_DIR")??At("runs/native");
#else
 static string Log=At("runs/native");
#endif
 Window w;
 bool test,closing,working,started;
 int page=-1;
 string[] names={"语音控制","指令清单","连接设备","语音合成","录音室","音频库","模型与测试","运行记录","电脑助手","Kuavo 机器人"};
 string glyphs="\uE720\uE8FD\uE772\uE767\uE7C8\uE8B7\uE713\uE81C\uE7F8\uE90F";
 List<Button> nav=new List<Button>();
 DispatcherTimer tick=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(130)};
 static Brush C(string s){return (Brush)new BrushConverter().ConvertFromString(s);}
 const string Ink="#192943",Sub="#617493",Blue="#365FDF",Teal="#067C69";
 T F<T>(string id) where T:FrameworkElement{return (T)w.FindName(id);}
 TextBlock T(string text,double size=14,string color=Ink,bool bold=false){
  return new TextBlock{Text=text,FontSize=size,Foreground=C(color),FontWeight=bold?FontWeights.SemiBold:FontWeights.Normal,TextWrapping=TextWrapping.Wrap,VerticalAlignment=VerticalAlignment.Center};
 }
 TextBlock Heading(string text){var t=T(text,17,Ink,true);t.Margin=new Thickness(0,0,0,14);return t;}
 static A Space<A>(A x,double bottom=12,double top=0) where A:FrameworkElement{x.Margin=new Thickness(0,top,0,bottom);return x;}
 static StackPanel V(params UIElement[] children){var panel=new StackPanel();foreach(var el in children)panel.Children.Add(el);return panel;}
 static WrapPanel Flow(params UIElement[] children){var p=new WrapPanel();foreach(var el in children)p.Children.Add(el);return p;}
 static DockPanel Line(UIElement body,params UIElement[] right){
  var p=new DockPanel();
  foreach(var el in right.Reverse()){DockPanel.SetDock(el,Dock.Right);p.Children.Add(el);}
  p.Children.Add(body);return p;
 }
 static Border Card(params UIElement[] children){
  return new Border{Background=Brushes.White,BorderBrush=C("#DFE6F1"),BorderThickness=new Thickness(1),CornerRadius=new CornerRadius(14),Padding=new Thickness(21,18,21,16),Margin=new Thickness(0,0,0,15),Child=V(children)};
 }
 static Grid Cols(params FrameworkElement[] cells){
  var p=new Grid();
  for(int i=0;i<cells.Length;i++){
   p.ColumnDefinitions.Add(new ColumnDefinition());
   var item=cells[i];var m=item.Margin;item.Margin=new Thickness(i==0?0:7,m.Top,i==cells.Length-1?0:7,m.Bottom);
   Grid.SetColumn(item,i);p.Children.Add(item);
  }return p;
 }
 Button B(string label,Func<Task> run,bool main=false){
  var b=new Button{Content=label};
  if(main){b.Background=C(Blue);b.Foreground=Brushes.White;b.FontWeight=FontWeights.SemiBold;}
  b.Click+=async delegate{await Safe(run);};return b;
 }
 Button Do(string label,Action run,bool main=false){return B(label,()=>{run();return Task.CompletedTask;},main);}
 static string S(D d,string key,string empty=""){return d!=null&&d.ContainsKey(key)&&d[key]!=null?d[key].ToString():empty;}
 static D Obj(D d,string k){return d!=null&&d.ContainsKey(k)?d[k] as D:null;}
 static IEnumerable<D> Rows(object data){return ((object[])data).Cast<D>();}
 static bool Yes(D d,string k){return S(d,k)=="True";}
 static string Now(){return DateTime.Now.ToString("HH:mm:ss");}
 void Say(string msg,bool bad=false){
  var t=F<TextBlock>("Notice");t.Text=msg;t.Foreground=C(bad?"#AE412E":"#415E83");
 }
 async Task Safe(Func<Task> run){
  try{await run();}catch(Exception e){if(!closing)Failure(e);}
 }
 void Failure(Exception e){
  Say(e is HttpRequestException?"本机服务没有响应，请检查连接。":e is TaskCanceledException?"等待超时，请稍后重试。":e.Message,true);
  try{File.AppendAllText(Path.Combine(Log,"error.log"),DateTime.Now+" "+e+Environment.NewLine);}catch{}
 }
 async Task Work(Func<Task> run){
  if(working||rec!=null){Say("请先结束当前任务。",true);return;}
  working=true;preview.IsEnabled=false;StopAudio();RefreshVoice();
  try{await run();}finally{working=false;preview.IsEnabled=true;RefreshVoice();}
 }
 static int code;
 [STAThread] public static int Main(string[] args){
  bool testing=args.Contains("--self-test"),first;
  using(var mutex=new Mutex(true,"Local\\VoiceStageNative"+(testing?"Test":""),out first)){
   if(!first){MessageBox.Show("声境已运行，请从任务栏切换到工作区。","声境");return 0;}
   try{
    Directory.CreateDirectory(Log);Directory.CreateDirectory(Data);
    var app=new Application();
    var d=new Desk{test=testing};
    using(var x=typeof(Desk).Assembly.GetManifestResourceStream("Shell.xaml")) d.w=(Window)System.Windows.Markup.XamlReader.Load(x);
    if(testing){d.w.ShowInTaskbar=false;d.w.WindowStartupLocation=WindowStartupLocation.Manual;d.w.Left=-16000;d.w.Top=-16000;}
    else{d.w.Width=Math.Min(1320,SystemParameters.WorkArea.Width*.94);d.w.Height=Math.Min(880,SystemParameters.WorkArea.Height*.94);}
    d.Init();
    app.Run(d.w);
   }catch(Exception e){code=1;File.WriteAllText(Path.Combine(Log,"startup.log"),e.ToString());if(!testing)MessageBox.Show(e.Message,"声境");}
   return code;
  }
 }
 void Init(){
  var rail=F<StackPanel>("Rail");
  nav.AddRange(new Button[names.Length]);
  foreach(int i in new[]{0,1,2,9,3,4,5,6,7,8}){
   int j=i;
   if(i==0||i==3||i==6){
    var h=T(i==0?"设备控制":i==3?"个人声音":"管理",12,"#8FA6C8");h.Margin=new Thickness(13,i==0?0:15,0,10);rail.Children.Add(h);
   }
   var b=Do("",()=>Go(j));var icon=T(glyphs[i].ToString(),16,"#C9DBFF");icon.FontFamily=new FontFamily("Segoe MDL2 Assets");icon.Margin=new Thickness(0,0,13,0);
   var row=new StackPanel{Orientation=Orientation.Horizontal};row.Children.Add(icon);row.Children.Add(T(names[i],14,"#F2F6FF"));
   b.Content=row;b.HorizontalContentAlignment=HorizontalAlignment.Left;b.Margin=new Thickness(0,0,0,4);
   nav[i]=b;rail.Children.Add(b);
  }
  F<Button>("PairLink").Click+=delegate{Go(2);};
  var pages=F<Grid>("Pages");
  foreach(var panel in new[]{VoiceHome(),CommandsPage(),ConnectPage(),SynthPage(),StudioPage(),LibraryPage(),ModelPage(),HistoryPage(),Home(),RobotPage()}){panel.VerticalAlignment=VerticalAlignment.Top;pages.Children.Add(panel);}
  InitPlayer();InitStage();Go(0);
  w.PreviewKeyDown+=async (s,e)=>{
   if(page==9&&e.Key==Key.F11){e.Handled=true;if(!e.IsRepeat)SetStage(!stageOn);return;}
   if(stageOn&&e.Key==Key.Escape){
    e.Handled=true;
    if(!e.IsRepeat)SetStage(false);
    if(!wakeOn&&!working&&rec==null)return;
   }
   if(page==9&&wakeOn&&e.Key==Key.Escape){StopWake();e.Handled=true;return;}
   if(page==9&&working&&e.Key==Key.Escape)cancelRobotCue=true;
   if(e.Key==Key.Escape){if(bar.Visibility==Visibility.Visible)abortTest=true;else if(mic!=null)mic.RecognizeAsyncCancel();else if(rec!=null)CancelRecording();else StopAudio();e.Handled=true;}
   if(e.Key==Key.F8&&!e.IsRepeat){e.Handled=true;await Safe(()=>Shortcut());}
  };
  tick.Tick+=delegate{F<TextBlock>("Time").Text=Now();UpdateAudio();UpdateDemo();if(stageOn)RefreshStage();};
  w.Closing+=(s,e)=>{
   if(!test&&(rec!=null||working||take!=null)&&MessageBox.Show(w,"退出将中断当前任务或丢弃未保存的录音。仍然退出吗？","声境",MessageBoxButton.YesNo)!=MessageBoxResult.Yes){e.Cancel=true;return;}
   closing=true;StopWake();HideRobotDraft();tick.Stop();CancelRecording();StopAudio();if(mic!=null)mic.Dispose();
   CloseChild(robotAsr);CloseChild(pair);CloseChild(server);http.Dispose();
  };
  w.ContentRendered+=async delegate{
   if(started)return;started=true;tick.Start();
   if(test){try{if(Environment.GetCommandLineArgs().Contains("--stage-test"))await TestStage();else if(Environment.GetCommandLineArgs().Contains("--wake-test"))await TestWake();else if(Environment.GetCommandLineArgs().Contains("--kuavo-test"))await RobotTest();else{await Launch();await Verify();}}catch(Exception e){code=2;Failure(e);}finally{w.Close();}}
   else{
    if(Environment.GetCommandLineArgs().Contains("--kuavo"))Go(9);
    await Safe(Launch);await Poll();
   }
  };
 }
 void Go(int i){
  if(rec!=null||mic!=null||working){Say("请先结束当前任务。",true);return;}
  if(i!=0&&i!=1&&preview.IsChecked==true)preview.IsChecked=false;
  if(stageOn)SetStage(false);
  F<Button>("StageLink").Visibility=i==9?Visibility.Visible:Visibility.Collapsed;
  if(page==9){StopWake();if(i!=9)HideRobotDraft();}
  F<Button>("PairLink").Visibility=i==9?Visibility.Collapsed:Visibility.Visible;
  page=i;F<TextBlock>("PageTitle").Text=names[i];
  for(int j=0;j<nav.Count;j++){
   F<Grid>("Pages").Children[j].Visibility=j==i?Visibility.Visible:Visibility.Collapsed;
   nav[j].Background=i==j?C("#315CD7"):Brushes.Transparent;
  }
  F<ScrollViewer>("Scroll").ScrollToHome();
  if(i==9){robotRoute.SelectedIndex=0;hotspot.Clear();ResetRobot();StartRobotAsr();Run(LoadWakeInputs);}
  if(i==0)RefreshVoice();
  if(i==6)LoadEvidence();
  if(i==5)Filter();
  if(i==7&&started)Run(History);
  if(i==2&&started&&!test)Run(PairStatus);
 }
 async void Run(Func<Task> job){await Safe(job);}

}
