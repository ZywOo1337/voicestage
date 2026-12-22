using System;
using System.IO;
using System.Diagnostics;
using System.Threading.Tasks;
using System.Security.Cryptography;
using D=System.Collections.Generic.Dictionary<string,object>;

sealed partial class Desk {
 // Only built-in prompts may use previously synthesized audio. Never cache device
 // responses by operation name: the entire current sentence must match.
 static string PromptHash(byte[] bytes){
  using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
 }
 static byte[] ReadKuavoPrompt(string text){
  try{
   string folder=At("runs/qwen17/kuavo-prompts");
   var manifest=new System.Web.Script.Serialization.JavaScriptSerializer().Deserialize<D>(File.ReadAllText(Path.Combine(folder,"manifest.json")));
   var clips=Obj(manifest,"clips");string name=S(clips,text);
   if(!System.Text.RegularExpressions.Regex.IsMatch(name,@"\A[a-f0-9]{64}\.wav\z"))return null;
   var version=Obj(manifest,"voice");
   foreach(string file in new[]{"runs/qwen17/lora01/best.safetensors","runs/qwen17/lora01/voices.safetensors",
     "runs/qwen17/lora01/train.json","models/qwen17/config.json","models/qwen17/speech_tokenizer/config.json",
     "tts/qwen_local.py","tts/qwen_decode.py","tts/qwen_fast.py"}){
    if(PromptHash(File.ReadAllBytes(At(file)))!=S(version,file))return null;
   }
   foreach(string file in new[]{"models/qwen17/model.safetensors","models/qwen17/speech_tokenizer/model.safetensors"}){
    long stamp=File.GetLastWriteTimeUtc(At(file)).Ticks-621355968000000000L;
    if(stamp.ToString()!=S(Obj(manifest,"weights"),file))return null;
   }
   string path=Path.Combine(folder,name);
   if(new FileInfo(path).Length>480128)return null;
   var wav=File.ReadAllBytes(path);
   if(wav.Length<1000||PromptHash(wav)+".wav"!=name)return null;
   return wav;
  }catch{return null;}
 }
 async Task<byte[]> RobotSpeech(string text,Func<bool> active,Action<string> progress,bool fixedText=true){
  if(!active())return null;
  if(fixedText&&!Yes(state,"vits")){
   var bytes=await Task.Run(()=>ReadKuavoPrompt(text));
   if(!active())return null;
   if(bytes!=null)return bytes;
  }
  if(!await WaitPersonalVoice(active,progress)||!active())return null;
  return await Bytes("audition",new{text,style="自然",live=true});
 }
}
