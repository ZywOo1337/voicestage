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

 TextBlock[] rates=new TextBlock[6];
 TextBlock assessment;
 ProgressBar bar;
 Button retest,download;
 bool abortTest;
 string evidence=Path.Combine(Log,"benchmark25.csv");
 Border ModelTest(){
  var cells=new Border[6];
  for(int i=0;i<6;i++){
   rates[i]=T("—",20,Ink,true);
   cells[i]=StepCell(new[]{"清晰原声","白噪声    5 dB","白噪声    0 dB","低通噪声    0 dB","低通噪声    −3 dB","低通噪声    −6 dB"}[i],rates[i],T(i==0?"目标 100%":"目标 ≥ 80%",13,Sub));
  }
  assessment=T("",13,Sub);
  bar=new ProgressBar{Minimum=0,Maximum=288,Height=5,Visibility=Visibility.Collapsed,Foreground=C(Blue),Margin=new Thickness(0,10,0,5)};
  retest=B("重新测试",async ()=>{
   if(bar.Visibility==Visibility.Visible){abortTest=true;return;}
   await Work(Benchmark);
  },true);
  download=Do("导出明细",()=>Save(File.ReadAllBytes(evidence),"识别测试.csv"));
  LoadEvidence();
  return Card(Space(Line(T("中文口令识别率",17,Ink,true),retest,download),8),
   Space(Cols(cells.Take(3).ToArray()),8),Cols(cells.Skip(3).ToArray()),bar,Space(assessment,3,11),
   T("本人 24 条口令，每条 2 段。六组共用 48 段留出录音，按整句转写精确匹配计分。噪声由程序按指定信噪比混入。",13,Sub));
 }
 Border LoopbackEvidence(){
  bool jitter=File.Exists(At("runs/delay_jitter02/summary.json"));
  string path=At(jitter?"runs/delay_jitter02/events.jsonl":"runs/delay_s2/events.jsonl");
  bool delayed=File.Exists(path)&&(jitter||File.Exists(At("runs/delay_s2/summary.json")));
  if(!delayed)path=Path.Combine(Log,"loopback.json");
  try{
   var rows=delayed?File.ReadAllLines(path).Select(x=>(D)json.DeserializeObject(x)).ToList():Rows(json.DeserializeObject(File.ReadAllText(path))).ToList();
   var tasks=rows.Where(r=>Yes(r,"ok")&&Yes(r,"live")).ToList();
   var played=rows.Select(r=>Obj(r,"playback")).Where(r=>r!=null).ToDictionary(r=>S(r,"task"));
   if(tasks.Count!=24||!tasks.Select(r=>S(r,"command")).OrderBy(x=>x).SequenceEqual(cmd.OrderBy(x=>x)))throw new InvalidDataException();
   var times=tasks.Select(r=>Convert.ToInt32(played[S(r,"task")]["first_ms"])).ToList();
   var label=T("24 条指令    /    平均 "+(times.Average()/1000).ToString("0.000")+" 秒    /    最慢 "+(times.Max()/1000.0).ToString("0.000")+" 秒    /    超过 3 秒 "+times.Count(t=>t>3000)+" 条",15,Ink,true);
   var csv=new StringBuilder("口令,识别毫秒,整句合成毫秒,输入至起播毫秒,首段合成毫秒,最长设备往返毫秒,测试环境\r\n");
   for(int i=0;i<tasks.Count;i++){
    var r=tasks[i];var gen=rows.First(x=>S(x,"task")==S(r,"task")&&x.ContainsKey("tts_ms"));
    csv.AppendLine(S(r,"command")+","+S(r,"asr_ms")+","+S(gen,"tts_ms")+","+times[i]+","+S(gen,"first_pcm_ms")+","+Rows(r["replies"]).Max(a=>Convert.ToInt32(a["ms"]))+(jitter?",双向波动模拟":delayed?",模拟往返 1500 ms":",本机双终端模拟"));
   }
   var save=Do("导出耗时",()=>Save(Encoding.UTF8.GetBytes("\uFEFF"+csv),"本机联调.csv"));
   return Card(Line(T(jitter?"弱网模拟    ·    双向延迟波动":delayed?"弱网模拟    ·    往返 1.5 秒":"本机联调耗时",17,Ink,true),save),Space(label,8,4),T("使用测试录音和本机两端程序，从提交录音计至检测到起播。未计入真实公网传输。真机数据请查看运行记录。",13,Sub));
  }catch(Exception e){
   if(test&&delayed)throw new InvalidDataException("无法加载联调证据",e);
   return new Border{Visibility=Visibility.Collapsed};
  }
 }
 void LoadEvidence(){
  download.IsEnabled=false;
  assessment.Text="点击重新测试，在本机识别录音，不发送控制指令。";
  if(!File.Exists(evidence))return;
  var rows=File.ReadAllLines(evidence).Skip(1).Select(x=>x.Split(',')).ToList();
  if(rows.Count!=288||rows.Any(r=>r.Length!=9))return;
  for(int i=0;i<6;i++){
   int n=rows.Skip(i*48).Take(48).Count(r=>r[4]=="1");
   rates[i].Text=(n*100.0/48).ToString("0.##")+"%    "+n+"/48";
   rates[i].Foreground=C(n>=(i==0?48:39)?Teal:"#AE412E");
  }
  assessment.Text="上次测试    "+File.GetLastWriteTime(evidence).ToString("MM-dd HH:mm")+"    "+rows[0][6];
  download.IsEnabled=true;
 }
 async Task Benchmark(){
  if(!hasInput)throw new Exception("识别模型尚未就绪。");
  bar.Value=0;bar.Visibility=Visibility.Visible;retest.Content="停止测试";download.IsEnabled=false;abortTest=false;
  foreach(var t in rates){t.Text="等待测试";t.Foreground=C(Sub);}
  assessment.Text="正在核对 48 段测试录音…";
  bool done=false;
  var ps=new ProcessStartInfo(At(".venv/Scripts/python.exe"),"-u native_benchmark.py --desktop"){
   UseShellExecute=false,WorkingDirectory=Root,CreateNoWindow=true,RedirectStandardInput=true,
   RedirectStandardOutput=true,StandardOutputEncoding=Encoding.UTF8,WindowStyle=ProcessWindowStyle.Hidden};
  ps.EnvironmentVariables["PYTHONUTF8"]="1";
  try{
   using(var p=Process.Start(ps)){
    try{
     while(!closing&&!abortTest){
      string line=await p.StandardOutput.ReadLineAsync();if(line==null)break;
      var d=json.Deserialize<D>(line);
      if(d.ContainsKey("error"))throw new Exception(S(d,"error"));
      if(Yes(d,"done")){done=true;break;}
      rates[Convert.ToInt32(d["group"])].Text=S(d,"hits")+" / "+S(d,"n");
      bar.Value=Convert.ToInt32(d["count"]);
      assessment.Text="正在识别    "+S(d,"count")+" / 288    ·    不会控制真实设备";
     }
    }finally{p.StandardInput.Close();}
   }
   if(!done&&!abortTest)throw new Exception("测试未完成，请检查语料和本机服务。");
   Say(done?"识别测试已完成，可导出逐条结果。":"已停止，保留上次完整结果。");
  }finally{
   bar.Visibility=Visibility.Collapsed;retest.Content="重新测试";LoadEvidence();
  }
 }
}

