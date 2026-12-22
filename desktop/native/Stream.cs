using System;
using System.IO;
using System.Text;
using System.Threading;
using System.Diagnostics;
using System.Net.Http;
using System.Windows;
using System.Windows.Controls;
using System.Threading.Tasks;
using D=System.Collections.Generic.Dictionary<string,object>;

sealed partial class Desk {
 CancellationTokenSource activeStream;
 static async Task<byte[]> ReadBlock(Stream source,int size,CancellationToken token){
  var buf=new byte[size];
  for(int n=0;n<size;){
   int got=await source.ReadAsync(buf,n,size-n,token);
   if(got==0)throw new EndOfStreamException();
   n+=got;
  }
  return buf;
 }
 static byte[] WaveFile(MemoryStream pcm){
  int n=(int)pcm.Length;
  using(var memory=new MemoryStream())
  using(var writer=new BinaryWriter(memory)){
   writer.Write(Encoding.ASCII.GetBytes("RIFF"));writer.Write(n+36);
   writer.Write(Encoding.ASCII.GetBytes("WAVEfmt "));writer.Write(16);
   writer.Write((short)1);writer.Write((short)1);writer.Write(24000);writer.Write(48000);
   writer.Write((short)2);writer.Write((short)16);
   writer.Write(Encoding.ASCII.GetBytes("data"));writer.Write(n);
   pcm.WriteTo(memory);
   return memory.ToArray();
  }
 }
 // Playback starts only after the returned task has an authenticated terminal reply.
 // Never replay a partially heard message through the fallback player.
 async Task<bool> StreamReply(D r,Stopwatch sw,bool micInput){
  string id=S(r,"task"),label=S(r,"spoken");
  using(var cancel=activeStream=new CancellationTokenSource(TimeSpan.FromSeconds(45)))
  using(var all=new MemoryStream()){
   var token=cancel.Token;
   bool startedPlaying=false;
   try{
    using(var res=await http.GetAsync(Base+"synth/"+id+"?pcm=1",HttpCompletionOption.ResponseHeadersRead,token)){
     if(!res.IsSuccessStatusCode||Header(res,"X-Voice-PCM")!="24000")return false;
     using(var input=await res.Content.ReadAsStreamAsync()){
      while(true){
       int n=BitConverter.ToInt32(await ReadBlock(input,4,token),0);
       if(n==0)break;
       if(n<0||n%2!=0||all.Length+n>2400000)throw new InvalidDataException();
       byte[] block=await ReadBlock(input,n,token);
       token.ThrowIfCancellationRequested();
       if(closing||read.IsChecked!=true){StopAudio();return true;}
       all.Write(block,0,n);
       if(!startedPlaying){
        feedback=new Feedback(test);
        firstMs=-1;voiceOrigin=micInput;taskId=id;playback=sw;track=label;paused=false;
        current=null;slider.IsEnabled=false;play.Content="暂停";F<TextBlock>("Track").Text=label;
        F<Button>("Save").IsEnabled=false;
        F<DockPanel>("Transport").Visibility=Visibility.Visible;
        if(micInput)soundMeta.Text=S(r,"style")+"    ·    流式合成";
        Say("正在播报    ·    "+label);
       }
       feedback.Append(block);
       if(!startedPlaying){startedPlaying=true;onset.Start();}
      }
     }
    }
    if(!startedPlaying)return false;
    token.ThrowIfCancellationRequested();
    current=WaveFile(all);feedback.Seal();return true;
   }catch(Exception){
    bool stopped=cancel.IsCancellationRequested||closing;
    if(feedback!=null)StopAudio();
    if(stopped)return true;
    if(!startedPlaying)return false;
    throw new Exception("语音传输中断，设备回执已保留。");
   }finally{activeStream=null;F<Button>("Save").IsEnabled=true;}
  }
 }
}
