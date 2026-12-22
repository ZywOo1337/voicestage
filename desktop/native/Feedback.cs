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

 // Short replies use the Windows audio device directly. The general purpose player
 // remains available for long clips, seeking and unsupported output formats.
 sealed class Feedback:IDisposable{
  [StructLayout(LayoutKind.Sequential,Pack=2)]
  struct Format{public ushort tag,channels;public uint rate,bps;public ushort align,bits,extra;}
  [StructLayout(LayoutKind.Sequential)]
  struct Header{public IntPtr data;public uint size,count;public UIntPtr user;public uint flags,loops;public IntPtr next,other;}
  [StructLayout(LayoutKind.Sequential,Size=12)]
  struct Time{public uint kind,value;}
  [DllImport("winmm.dll")]static extern uint waveOutOpen(out IntPtr handle,uint id,ref Format f,IntPtr callback,IntPtr instance,uint flags);
  [DllImport("winmm.dll")]static extern uint waveOutPrepareHeader(IntPtr handle,IntPtr hdr,int size);
  [DllImport("winmm.dll")]static extern uint waveOutWrite(IntPtr handle,IntPtr hdr,int size);
  [DllImport("winmm.dll")]static extern uint waveOutGetPosition(IntPtr handle,ref Time value,int size);
  [DllImport("winmm.dll")]static extern uint waveOutPause(IntPtr handle);
  [DllImport("winmm.dll")]static extern uint waveOutRestart(IntPtr handle);
  [DllImport("winmm.dll")]static extern uint waveOutReset(IntPtr handle);
  [DllImport("winmm.dll")]static extern uint waveOutUnprepareHeader(IntPtr handle,IntPtr hdr,int size);
  [DllImport("winmm.dll")]static extern uint waveOutClose(IntPtr handle);
  IntPtr handle;
  readonly List<Tuple<IntPtr,IntPtr>> buffers=new List<Tuple<IntPtr,IntPtr>>();
  bool sealedStream;
  readonly bool mute;
  int size=Marshal.SizeOf(typeof(Header));
  public double Duration;
  static void Check(uint rc){if(rc!=0)throw new InvalidOperationException("音频输出错误 "+rc);}
  public Feedback(bool mute){
   this.mute=mute;
   var fmt=new Format{tag=1,channels=1,rate=24000,bps=48000,align=2,bits=16};
   Check(waveOutOpen(out handle,uint.MaxValue,ref fmt,IntPtr.Zero,IntPtr.Zero,0));
  }
  public Feedback(byte[] wav,bool mute):this(mute){
   try{
   if(wav.Length<46||BitConverter.ToUInt16(wav,20)!=1||BitConverter.ToUInt16(wav,22)!=1||
      BitConverter.ToUInt32(wav,24)!=24000||BitConverter.ToUInt16(wav,34)!=16||
      Encoding.ASCII.GetString(wav,36,4)!="data")throw new InvalidOperationException();
   int length=BitConverter.ToInt32(wav,40);
   if(length<=0||length!=wav.Length-44)throw new InvalidOperationException();
   Append(wav,44);Seal();
   }catch{Dispose();throw;}
  }
  public void Append(byte[] bytes,int offset=0){
   int length=bytes.Length-offset;
   if(sealedStream||handle==IntPtr.Zero||length<=0||length%2!=0)throw new InvalidOperationException();
   IntPtr data=IntPtr.Zero,hdr=IntPtr.Zero;
   try{
    hdr=Marshal.AllocHGlobal(size);data=Marshal.AllocHGlobal(length);
    if(mute)Marshal.Copy(new byte[length],0,data,length);else Marshal.Copy(bytes,offset,data,length);
    Marshal.StructureToPtr(new Header{data=data,size=(uint)length},hdr,false);
    Check(waveOutPrepareHeader(handle,hdr,size));
   }catch{
    if(hdr!=IntPtr.Zero)Marshal.FreeHGlobal(hdr);
    if(data!=IntPtr.Zero)Marshal.FreeHGlobal(data);
    throw;
   }
   buffers.Add(Tuple.Create(hdr,data));
   Check(waveOutWrite(handle,hdr,size));
   Duration+=length/48000.0;
  }
  public void Seal(){sealedStream=true;}
  public void Pause(bool pause){if(pause)waveOutPause(handle);else waveOutRestart(handle);}
  public bool Done{get{return sealedStream&&buffers.Count>0&&(((Header)Marshal.PtrToStructure(buffers[buffers.Count-1].Item1,typeof(Header))).flags&1)!=0;}}
  public double Seconds{
   get{
    Time time=new Time{kind=1};
    if(waveOutGetPosition(handle,ref time,12)!=0)return 0;
    return time.value/(time.kind==2?24000.0:time.kind==4?48000.0:1000.0);
   }
  }
  public void Dispose(){
   if(handle!=IntPtr.Zero){
    waveOutReset(handle);
    foreach(var item in buffers)waveOutUnprepareHeader(handle,item.Item1,size);
    waveOutClose(handle);handle=IntPtr.Zero;
   }
   foreach(var item in buffers){Marshal.FreeHGlobal(item.Item1);Marshal.FreeHGlobal(item.Item2);}
   buffers.Clear();
  }
 }
}
