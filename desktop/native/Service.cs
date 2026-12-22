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
#if LOOPBACK_TEST
 const string Base="http://127.0.0.1:18768/api/",PairBase="http://127.0.0.1:18770/";
#else
 const string Base="http://127.0.0.1:8768/api/",PairBase="http://127.0.0.1:8770/";
#endif
 HttpClient http=new HttpClient(new HttpClientHandler{UseProxy=false,AllowAutoRedirect=false}){Timeout=TimeSpan.FromSeconds(50)};
 JavaScriptSerializer json=new JavaScriptSerializer{MaxJsonLength=16000000};
 Process server=null,pair;
 D state,collection;
 bool loading;
 async Task<byte[]> Bytes(string route,object body=null,Action<HttpResponseMessage> inspect=null){
  var url=route.StartsWith(PairBase)?route:Base+route;
  using(var req=new HttpRequestMessage(body==null?HttpMethod.Get:HttpMethod.Post,url)){
   req.Headers.ExpectContinue=false;
   if(body!=null)req.Content=body is byte[]? (HttpContent)new ByteArrayContent((byte[])body):new StringContent(json.Serialize(body),Encoding.UTF8,"application/json");
   using(var res=await http.SendAsync(req)){
    byte[] bytes=await res.Content.ReadAsByteArrayAsync();
    if(!res.IsSuccessStatusCode)throw new Exception(bytes.Length>240?"本机服务未能处理请求。":Encoding.UTF8.GetString(bytes));
    if(inspect!=null)inspect(res);
    return bytes;
   }
  }
 }
 async Task<D> Api(string route,object body=null){return (D)json.DeserializeObject(Encoding.UTF8.GetString(await Bytes(route,body)));}
 Process Child(string script){
  var ps=new ProcessStartInfo(At(".venv/Scripts/python.exe"),"-u "+script){UseShellExecute=false,WorkingDirectory=Root,CreateNoWindow=true,RedirectStandardInput=true,WindowStyle=ProcessWindowStyle.Hidden};
  ps.EnvironmentVariables["PYTHONUTF8"]="1";ps.EnvironmentVariables["NO_BROWSER"]="1";
  return Process.Start(ps);
 }
 void CloseChild(Process p){
  if(p==null)return;
  try{if(!p.HasExited)p.StandardInput.Close();}catch{}p.Dispose();
 }
 async Task<bool> Check(){
  D m;
  try{m=await Api("info");}catch(HttpRequestException){return false;}
  if(S(m,"app")!="VoiceStage")throw new Exception("端口 8768 已被其他程序占用。");
  Update(m);return true;
 }
 async Task Launch(){
  if(loading)return;
  loading=true;
  try{
   bool listening=true;
   try{
    int port=new Uri(Base).Port;
    listening=System.Net.NetworkInformation.IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners().Any(ep=>ep.Port==port);
   }catch(System.Net.NetworkInformation.NetworkInformationException){}
   if(!listening||!await Check()){
#if LOOPBACK_TEST
    throw new Exception("隔离测试服务未启动");
#else
    Say("正在启动识别和语音合成服务…");
    if(server==null||server.HasExited)server=Child("desktop_host.py");
    for(int i=0;i<360&&!closing;i++){
     await Task.Delay(400);
     if(await Check())break;
     if(server.HasExited||i==359)throw new Exception("模型服务启动失败，请查看 runs/show/desktop-service.log。");
     if(i>0&&i%25==0&&!working)Say("正在加载本地模型… 已等待 "+(i*4/10)+" 秒。Kuavo 页可先做本机预演。");
    }
#endif
   }
   await ReloadClips();
   if(!working)Say("就绪    ·    F8 语音输入     /     Esc 停止播放或取消录音");
  }finally{loading=false;}
 }
 async Task Poll(){
  while(!closing){
   await Task.Delay(state!=null&&!Yes(state,"vits")&&S(state,"speaker")!="系统试播"?450:1900);
   if(closing)return;
   try{
    if(!await Check())throw new HttpRequestException();
    if(collection==null&&!loading)await ReloadClips();
   }catch{Update(null);}
   if(page==2&&!closing)await Safe(PairStatus);
  }
 }
 bool Online(string k){return state!=null&&((object[])state["online"]).Contains(k);}
 void Update(D data){
  state=data;
  var h=F<TextBlock>("Health");
  bool ready=Yes(state,"vits")&&hasInput;
  string speaker=S(state,"speaker","正在加载");
  if(page==9&&(speaker=="正在加载"||speaker=="千问加载中"))speaker="实时合成加载中";
  h.Text=state==null?"服务已断开  ·  请在模型与测试中重连":ready?"●   本地模型就绪":"●   "+speaker;
  h.Foreground=C(ready?Teal:Sub);
  F<Button>("PairLink").Content="设备连接    "+(state==null?0:((object[])state["online"]).Length)+" / 2";
  for(int i=0;i<2;i++){
   string k=i==0?"phone":"pad";
    string net=S(Obj(state,"rtt"),k);
    int delay;
    if(pairLatency[i]!=null){
     bool measured=int.TryParse(net,out delay);
     pairLatency[i].Text=measured?"往返 "+delay+" ms"+(delay>1500?"    ·    延迟偏高，建议换线":""):Online(k)?"等待测速回执…":"请用"+(i==0?"手机":"平板")+"扫码";
     pairLatency[i].Foreground=C(measured&&delay>1500?"#AD432F":measured?Teal:Sub);
    }
   foreach(var t in new[]{devices[i],paired[i],controls[i]}){
    if(t!=paired[i]&&demo)continue;
    string status=S(Obj(state,"states"),k);
    t.Text=Online(k)?"已连接"+(status==""?"":"    "+status)+(t==devices[i]&&net!=""?"    ·    "+net+" ms":""):"未连接";
    t.Foreground=C(Online(k)?Teal:Sub);
   }
  }
  ShowModels();RefreshVoice();
 }

}

