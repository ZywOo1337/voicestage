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

sealed class Recorder:IDisposable{
 [StructLayout(LayoutKind.Sequential,Pack=2)]
 struct Format{public ushort tag,channels;public uint rate,bps;public ushort align,bits,extra;}
 [StructLayout(LayoutKind.Sequential)]
 struct Header{public IntPtr data;public uint size,count;public UIntPtr user;public uint flags,loops;public IntPtr next,other;}
 [DllImport("winmm.dll")]static extern uint waveInOpen(out IntPtr h,uint id,ref Format f,IntPtr cb,IntPtr arg,uint options);
 [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)]
 struct InputCaps{
  public ushort mid,pid;public uint version;
  [MarshalAs(UnmanagedType.ByValTStr,SizeConst=32)] public string name;
  public uint formats;public ushort channels,reserved;
 }
 [DllImport("winmm.dll")]static extern uint waveInGetNumDevs();
 [DllImport("winmm.dll",CharSet=CharSet.Unicode)]static extern uint waveInGetDevCapsW(UIntPtr id,out InputCaps caps,uint size);
 static uint DeviceId(string name){
  if(String.IsNullOrEmpty(name))return uint.MaxValue;
  uint selected=uint.MaxValue;
  for(uint i=0;i<waveInGetNumDevs();i++){
   InputCaps info;
   if(waveInGetDevCapsW(new UIntPtr(i),out info,(uint)Marshal.SizeOf(typeof(InputCaps)))==0&&info.name==name){
    if(selected!=uint.MaxValue)throw new Exception("存在同名输入设备，请在 Windows 中选择默认麦克风。");
    selected=i;
   }
  }
  if(selected==uint.MaxValue)throw new Exception("所选麦克风已变化，请重新选择。");
  return selected;
 }
 [DllImport("winmm.dll")]static extern uint waveInPrepareHeader(IntPtr h,IntPtr block,int size);
 [DllImport("winmm.dll")]static extern uint waveInAddBuffer(IntPtr h,IntPtr block,int size);
 [DllImport("winmm.dll")]static extern uint waveInStart(IntPtr h);
 [DllImport("winmm.dll")]static extern uint waveInReset(IntPtr h);
 [DllImport("winmm.dll")]static extern uint waveInUnprepareHeader(IntPtr h,IntPtr block,int size);
 [DllImport("winmm.dll")]static extern uint waveInClose(IntPtr h);
 IntPtr h,data,block;
 int size=Marshal.SizeOf(typeof(Header));
 bool prepared;
 public Stopwatch time=new Stopwatch();
 static void Check(uint n){if(n!=0)throw new Exception("无法录音，请检查 Windows 默认麦克风和隐私权限。错误 "+n);}
 public Recorder(string device=null){
  var fmt=new Format{tag=1,channels=1,rate=16000,bps=32000,align=2,bits=16};
  try{
   Check(waveInOpen(out h,DeviceId(device),ref fmt,IntPtr.Zero,IntPtr.Zero,0));
   data=Marshal.AllocHGlobal(480000);block=Marshal.AllocHGlobal(size);
   Marshal.StructureToPtr(new Header{data=data,size=480000},block,false);
   Check(waveInPrepareHeader(h,block,size));prepared=true;
   Check(waveInAddBuffer(h,block,size));Check(waveInStart(h));time.Start();
  }catch{Dispose();throw;}
 }
 public byte[] Finish(){
  Check(waveInReset(h));
  int n=(int)((Header)Marshal.PtrToStructure(block,typeof(Header))).count;
  if(n<9600)throw new Exception("录音过短，请至少录制 0.3 秒。");
  byte[] pcm=new byte[n];Marshal.Copy(data,pcm,0,n);return Wav(pcm);
 }
 public static byte[] Wav(byte[] pcm){
  using(var output=new MemoryStream())using(var b=new BinaryWriter(output)){
   b.Write(Encoding.ASCII.GetBytes("RIFF"));b.Write(36+pcm.Length);b.Write(Encoding.ASCII.GetBytes("WAVEfmt "));
   b.Write(16);b.Write((short)1);b.Write((short)1);b.Write(16000);b.Write(32000);b.Write((short)2);b.Write((short)16);
   b.Write(Encoding.ASCII.GetBytes("data"));b.Write(pcm.Length);b.Write(pcm);return output.ToArray();
  }
 }
 public void Dispose(){
  if(h!=IntPtr.Zero){waveInReset(h);if(prepared)waveInUnprepareHeader(h,block,size);waveInClose(h);h=IntPtr.Zero;}
  if(block!=IntPtr.Zero){Marshal.FreeHGlobal(block);block=IntPtr.Zero;}
  if(data!=IntPtr.Zero){Marshal.FreeHGlobal(data);data=IntPtr.Zero;}
 }

}
