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
 Recorder rec;
 byte[] take;
 D line;
 TextBlock prompt,quality,progress,count;
 Button capture,store,hear,original;
 TextBox search;
 ComboBox filter;
 ListView library;
 List<D> lines=new List<D>();
 class Clip{
  public string key,file,label,text;
  public override string ToString(){return label+"       "+text;}
 }
 async Task ReloadClips(){
  collection=await Api("clips");
  lines=Rows(collection["lines"]).ToList();
  var saved=Obj(collection,"saved");
  count.Text="原声录音    "+saved.Count+" / "+lines.Count;
  if(line==null)Choose(lines.FirstOrDefault(r=>!saved.ContainsKey(S(r,"key")))??lines[0]);
  Filter();
 }
 StackPanel LibraryPage(){
  search=new TextBox{ToolTip="搜索文本、语气或编号",Margin=new Thickness(0,0,9,6),Height=40};
  filter=new ComboBox{ItemsSource=new[]{"全部音频","合成语音","原声录音","识别口令","合成语料"},SelectedIndex=0,Width=130,Height=39,Padding=new Thickness(10,7,0,0),Margin=new Thickness(0,0,9,6)};
  count=T("正在读取音频…",14,Sub);
  library=new ListView{Height=315,FontSize=15};library.SetValue(TextBlock.LineHeightProperty,32.0);
  search.TextChanged+=delegate{Filter();};filter.SelectionChanged+=delegate{Filter();};
  library.MouseDoubleClick+=delegate{Run(()=>UseClip(false));};
  return V(Card(Space(Line(T("搜索文本、语气或编号",16,Ink,true),count)),Line(search,filter,B("刷新",ReloadClips)),
    Space(library,14,8),Flow(B("播放",()=>UseClip(false),true),B("导出 WAV",()=>UseClip(true)),
    Do("原声与合成对比",Compare),Do("在录音室打开",()=>{var clip=Selected();if(clip.key!=null){if(Choose(lines.First(d=>S(d,"key")==clip.key)))Go(4);}else Say("请选择一条原声录音。");}),
    B("导出录音表",async ()=>Save(await Bytes("clips.csv"),"录音清单.csv")))),
    T("双击即可试听。对比时先播放原声，再用个人模型现场合成同一句话。",13,Sub));
 }
 Clip Selected(){var item=library.SelectedItem as Clip;if(item==null)throw new Exception("请先选择一段音频。");return item;}
 void Filter(){
  if(library==null)return;
  int mode=filter.SelectedIndex;var list=new List<Clip>();var selected=library.SelectedItem as Clip;
  if(mode<=1)foreach(string f in Directory.GetFiles(Data,"*.wav").OrderByDescending(x=>x)){
   string meta=Path.ChangeExtension(f,"txt");
   if(File.Exists(meta))list.Add(new Clip{file=f,label="合成    "+File.GetLastWriteTime(f).ToString("MM-dd HH:mm"),text=File.ReadAllText(meta)});
  }
  if(mode!=1&&collection!=null)foreach(var l in lines){
   string k=S(l,"key");bool asr=S(l,"kind")=="asr";
   if(!Obj(collection,"saved").ContainsKey(k)||mode==3&&!asr||mode==4&&asr)continue;
   list.Add(new Clip{key=k,label="原声    "+k+"    "+S(l,"style"),text=S(l,"text")});
  }
  var shown=list.Where(x=>x.ToString().IndexOf(search.Text.Trim(),StringComparison.OrdinalIgnoreCase)>=0).ToList();
  library.ItemsSource=shown;
  library.SelectedItem=shown.FirstOrDefault(c=>selected!=null&&c.file==selected.file&&c.key==selected.key)??shown.FirstOrDefault();
  count.Text=shown.Count+" 条"+(collection==null?"":"    ·    已录 "+Obj(collection,"saved").Count+" / "+lines.Count);
 }
 async Task UseClip(bool save){
  if(rec!=null||working)return;
  var c=Selected();var bytes=c.key==null?File.ReadAllBytes(c.file):await Bytes("clip/"+c.key);
  if(save)Save(bytes,(c.key??"合成音频")+".wav");else Play(bytes,c.text);
 }
 void Compare(){
  var c=Selected();if(c.key==null){Say("请选择一条原声录音。");return;}
  Run(()=>Work(async ()=>{
   var row=lines.First(d=>S(d,"key")==c.key);
   string style=S(row,"kind")=="asr"?"自然":S(row,"style");
   Say("正在合成同一句话…");
   var raw=await Bytes("clip/"+c.key);
   var synth=await Bytes("audition",new{text=c.text,style,live=true});
   Play(raw,"原声  ·  "+c.text,null,null,()=>Play(synth,"合成  ·  "+c.text));
  }));
 }
 StackPanel StudioPage(){
  prompt=T("正在加载采集文本…",24,Ink,true);progress=T("",13,Sub);quality=T("录音结束后自动检查时长、电平和削波。",14,Sub);
  capture=B("开始录音   F8",ToggleRecord,true);
  hear=Do("试听新录音",()=>Play(take,"录音草稿"));
  store=B("保存录音",SaveTake);
  original=B("试听原声",async ()=>{if(rec==null&&line!=null)Play(await Bytes("clip/"+S(line,"key")),S(line,"text"));});
  hear.IsEnabled=store.IsEnabled=original.IsEnabled=false;
  return V(Card(Heading("采集文本"),Space(progress),Space(prompt,25,20),
    Flow(Do("上一条",()=>Step(-1)),Do("下一条",()=>Step(1)),Do("下条未录",()=>Step(0)),original)),
    Card(Heading("麦克风录音"),Space(T("Windows 默认输入设备    ·    16 kHz    /    16 bit    /    单声道    ·    最长 15 秒",14,Sub),20),
    Flow(capture,hear,store),Space(quality,8,16)),T("重新保存会先备份旧录音。新增或更改录音不会自动重新训练模型。",13,Sub));
 }
 void Step(int delta){
  if(line==null)return;
  int i=lines.IndexOf(line),n=lines.Count;
  if(delta!=0){Choose(lines[(i+n+delta)%n]);return;}
  for(int j=1;j<=n;j++){
   var r=lines[(i+j)%n];if(!Obj(collection,"saved").ContainsKey(S(r,"key"))){Choose(r);return;}
  }Say("所有文本都已录制。");
 }
 bool Choose(D row){
  if(rec!=null||working)return false;
  if(take!=null&&MessageBox.Show(w,"切换将丢弃未保存的录音。继续吗？","录音室",MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return false;
  line=row;take=null;prompt.Text=S(row,"text");string k=S(row,"key");
  original.IsEnabled=Obj(collection,"saved").ContainsKey(k);
  progress.Text=(lines.IndexOf(row)+1)+" / "+lines.Count+"      "+k+"      "+S(row,"style")+"      "+(original.IsEnabled?"已录制":"未录制");
  store.IsEnabled=hear.IsEnabled=false;quality.Text="录音结束后自动检查时长、电平和削波。";return true;
 }
 void CancelRecording(){
  if(rec!=null){rec.Dispose();rec=null;}
  if(page==9)RobotCapture(false);
  preview.IsEnabled=!working;capture.Content="开始录音   F8";RefreshVoice();Say("录音已结束。");
 }
 async Task ToggleRecord(){
  if(page==9&&wakeOn){Say("唤醒正在监听，直接喊「夸父」即可。手动录音请先关闭唤醒。");return;}
  if(working)return;
  if(rec==null){
   if(page==4&&line==null)return;
   if(page==0&&(!hasInput||(!hasPair&&!demo))){Say("请检查模型，连接设备或进入本机预演。",true);return;}
   StopAudio();rec=new Recorder(page==9&&wakeDevice.SelectedIndex>0?((ComboBoxItem)wakeDevice.SelectedItem).Content.ToString():null);preview.IsEnabled=false;
   if(page==9){RobotCapture(true);return;}
   if(page==4)capture.Content="停止录音   F8";
   else{RefreshVoice();Say("请说一句指令，按 F8 结束。");}return;
  }
  var watch=Stopwatch.StartNew();
  byte[] wav;
  try{wav=rec.Finish();}finally{CancelRecording();}
  bool studio=page==4;
  await Work(async ()=>{
   if(page==9){await RobotRequest(null,wav);}
   else if(studio){
    take=wav;hear.IsEnabled=true;store.IsEnabled=false;quality.Text="正在检查…";
    var info=await Api("check?key="+S(line,"key"),wav);
    store.IsEnabled=S(info,"fail")=="";
    quality.Text=S(info,"duration")+" 秒    ·    峰值 "+S(info,"peak_db")+" dBFS    ·    "+(store.IsEnabled?"可保存":S(info,"fail"))+"  "+string.Join("，",(object[])info["notes"]);
   }else{
    await VoiceRequest(wav,watch);
   }
  });
 }
 Task SaveTake(){return Work(async ()=>{
  string k=S(line,"key");bool old=Obj(collection,"saved").ContainsKey(k);
  if(old&&MessageBox.Show(w,"备份旧录音并保存这次录音吗？","录音室",MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return;
  await Api("clip/"+k+(old?"?retake=1":""),take);
  take=null;hear.IsEnabled=store.IsEnabled=false;original.IsEnabled=true;Say("已保存 "+k);
  progress.Text=progress.Text.Replace("未录制","已录制");await ReloadClips();
 });}

}
