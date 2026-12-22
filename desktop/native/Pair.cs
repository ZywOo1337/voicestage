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
 Image[] qrs=new Image[2];
 TextBlock[] paired=new TextBlock[2];
 TextBlock pairHint;
 TextBlock[] pairLatency=new TextBlock[2];
 ComboBox relay;
 string qrVersion="";
 bool pollPair;
 Button openPair,stopPair;
 StackPanel ConnectPage(){
  openPair=B("开启公网配对",StartPair,true);
  relay=new ComboBox{Width=205,Padding=new Thickness(9,7,9,7),Margin=new Thickness(0,0,8,0)};
  relay.Items.Add("线路一  ·  localhost.run");
  relay.Items.Add("线路二  ·  Cloudflare");
  relay.SelectedIndex=0;
  stopPair=Do("关闭公网",StopPair);stopPair.IsEnabled=false;
  var cards=new Border[2];
  for(int i=0;i<2;i++){
   paired[i]=T("未连接",14,Sub);
   qrs[i]=new Image{Width=216,Height=216,Margin=new Thickness(0,8,0,8)};
   RenderOptions.SetBitmapScalingMode(qrs[i],BitmapScalingMode.NearestNeighbor);
   pairLatency[i]=T("配对后显示往返时间",13,Sub);
   cards[i]=Card(Line(T(i==0?"iPhone    计时器":"iPad    课件",17,Ink,true),paired[i]),qrs[i],pairLatency[i]);
  }
  pairHint=T("公网未开启",14,Sub);
  return V(Card(Line(Heading("跨网络配对"),Do("返回语音控制",()=>Go(0),true)),Space(T("手机和平板可以使用不同网络。扫码后保持终端在前台，看到「已连接」后返回语音控制。请勿分享配对码。",14,Sub)),
    Flow(relay,openPair,stopPair,B("刷新状态",PairStatus)),Space(pairHint,0,6)),Cols(cards),T("每 4 秒测量一次。延迟持续偏高时，可关闭公网、切换线路后重新扫码。连接最长有效 4 小时。",13,Sub));
 }
 async Task StartPair(){
  if(pair!=null&&!pair.HasExited||pollPair)return;
  if(!await Check())throw new Exception("请先重连本地服务。");
  await PairStatus();if(!openPair.IsEnabled||pollPair)return;
  if(MessageBox.Show(w,relay.SelectedItem+"\n将通过临时公网中继连接你的手机和平板，设备指令与回执会通过中继传输。开启吗？","公网配对",MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return;
  pair=Child("public_pair.py --native"+(relay.SelectedIndex==1?" --cloudflare":""));relay.IsEnabled=openPair.IsEnabled=false;pairHint.Text="正在建立连接…";
 }
 void StopPair(){
  if(MessageBox.Show(w,"关闭公网将断开已配对的远程设备。","结束连接",MessageBoxButton.OKCancel)!=MessageBoxResult.OK)return;
  CloseChild(pair);pair=null;ClearPair();stopPair.IsEnabled=false;pairHint.Text="正在关闭公网连接…";
 }
 void ClearPair(){qrVersion="";foreach(var q in qrs)q.Source=null;}
 async Task PairStatus(){
  if(pollPair)return;pollPair=true;
  try{
   var data=await Api(PairBase+"status?native=1");
   openPair.IsEnabled=false;stopPair.IsEnabled=pair!=null&&!pair.HasExited;
   if(!Yes(data,"ready")){pairHint.Text="正在等待公网连接…";ClearPair();return;}
   bool legacy=!data.ContainsKey("qr");
   pairHint.Text=legacy?"正在使用旧版已开启的公网连接    ·    请在原程序关闭":
    "公网已连接    ·    有效至 "+DateTimeOffset.FromUnixTimeSeconds((long)Convert.ToDouble(data["expires"])).LocalDateTime.ToString("MM-dd HH:mm")+(stopPair.IsEnabled?"":"    ·    请在原程序关闭");
   if(qrVersion==S(data,"version"))return;
   if(legacy){
    // Existing 1.x pairing processes expose the two inline PNGs only in the local dashboard.
    var images=System.Text.RegularExpressions.Regex.Matches(Encoding.UTF8.GetString(await Bytes(PairBase)),@"src=""(data:image/png;base64,[A-Za-z0-9+/=]+)""");
    if(images.Count!=2){ClearPair();pairHint.Text="旧版配对码不可用，请在原程序结束连接。";return;}
    data["qr"]=new D{{"phone",images[0].Groups[1].Value},{"pad",images[1].Groups[1].Value}};
   }
   for(int i=0;i<2;i++){
    string encoded=S(Obj(data,"qr"),i==0?"phone":"pad").Split(',').Last();
    using(var mem=new MemoryStream(Convert.FromBase64String(encoded))){
     var bmp=new BitmapImage();bmp.BeginInit();bmp.CacheOption=BitmapCacheOption.OnLoad;bmp.StreamSource=mem;bmp.EndInit();qrs[i].Source=bmp;
    }
   }
   qrVersion=S(data,"version");
  }catch(HttpRequestException){
   ClearPair();bool alive=pair!=null&&!pair.HasExited;openPair.IsEnabled=!alive;stopPair.IsEnabled=alive;
   pairHint.Text=alive?"正在建立连接…":pair==null?"公网未开启，开启后显示配对码。":"公网连接已结束，可重新开启。";
  }finally{pollPair=false;relay.IsEnabled=openPair.IsEnabled;}
 }

}
