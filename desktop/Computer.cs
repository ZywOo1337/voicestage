using System;
using System.Diagnostics;
using System.IO;
using System.Speech.Recognition;
using System.Windows.Forms;

sealed partial class StageWindow {
    const string Commands="打开计算器 打开记事本 打开课程报告 最大化窗口 还原窗口 窗口置顶 取消置顶 现在几点 准备一分钟演讲 准备三分钟演讲 准备五分钟演讲 开始展示 中场休息 恢复展示 结束展示 下一页 上一页 查询剩余时间 打开课件 回到首页 跳到末页 查询页码 展示波形 展示频谱 显示总结 关闭课件 开始计时 暂停计时 继续计时 重置计时 设为一分钟 设为三分钟 设为五分钟 增加一分钟 减少一分钟";
    SpeechRecognitionEngine mic;
    void Reply(string s){
        if(!IsDisposed && browser.Source!=null && browser.Source.GetLeftPart(UriPartial.Path)==Url)
            browser.CoreWebView2.PostWebMessageAsString("pc:"+s);
    }
    static SpeechRecognitionEngine Grammar(){
        var culture=System.Globalization.CultureInfo.GetCultureInfo("zh-CN");
        var engine=new SpeechRecognitionEngine(culture);
        var grammar=new GrammarBuilder{Culture=culture};
        grammar.Append(new Choices(Commands.Split(' ')));
        engine.LoadGrammar(new Grammar(grammar));
        engine.InitialSilenceTimeout=TimeSpan.FromSeconds(4);
        engine.BabbleTimeout=TimeSpan.FromSeconds(4);
        return engine;
    }
    void Listen(){
        if(mic!=null)return;
        var engine=mic=Grammar();
        try{
            engine.SetInputToDefaultAudioDevice();
            engine.RecognizeCompleted+=(s,e)=>{
                string answer="error:没听清，请靠近麦克风再说一次";
                if(!e.Cancelled && e.Error==null && e.Result!=null && e.Result.Confidence>=0.65)
                    answer="heard:"+e.Result.Text;
                if(IsDisposed)return;
                BeginInvoke(new Action(()=>{
                    if(mic!=engine)return;
                    mic=null;
                    engine.Dispose();
                    Reply(answer);
                }));
            };
            engine.RecognizeAsync(RecognizeMode.Single);
            Reply("listening");
        }catch{mic=null;engine.Dispose();throw;}
    }
    void Computer(string action){
        try{
            switch(action){
                case "hello": Reply("ready");return;
                case "cancel": if(mic!=null)mic.RecognizeAsyncCancel();return;
                case "listen": Listen();return;
                case "max": WindowState=FormWindowState.Maximized;break;
                case "normal": WindowState=FormWindowState.Normal;break;
                case "pin": TopMost=true;break;
                case "unpin": TopMost=false;break;
                case "notes": case "calc":
                    Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,action=="notes"?"notepad.exe":"calc.exe")){UseShellExecute=false});
                    break;
                case "report":
                    string path=At(@"课程报告\扩展版\项目作者_0000000000_语音人机交互设计_57页.pdf");
                    if(!File.Exists(path)){Reply("error:找不到课程报告");return;}
                    Process.Start(new ProcessStartInfo(path){UseShellExecute=true});break;
                default:return;
            }
            Reply("ok:"+action);
        }catch(Exception){Reply(action=="listen"?"error:请检查默认麦克风和 Windows 中文语音组件":"error:Windows 未能执行该操作");}
    }
}
