using System;
using System.IO;
using System.Diagnostics;
using System.Drawing;
using System.Windows.Forms;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using System.Reflection;
using System.Web.Script.Serialization;
using System.Collections.Generic;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("声境 VoiceStage")]
[assembly: AssemblyProduct("声境")]
[assembly: AssemblyDescription("数字语音处理 · 多终端演示")]
[assembly: AssemblyVersion("1.2.0.0")]

sealed partial class StageWindow:Form {
    const string Url="http://127.0.0.1:8768/";
    static readonly string Root=AppDomain.CurrentDomain.BaseDirectory;
    static string At(string p){return Path.Combine(Root,p);}
    static bool testing;
    static int exitCode;
    readonly WebView2 browser=new WebView2();
    Process ownService;
    FormWindowState savedState;
    Rectangle savedBounds;

    [STAThread]
    static int Main(string[] args){
        testing=Array.IndexOf(args,"--self-test")>=0;
        bool first;
        using(var mutex=new Mutex(true,"Local\\VoiceStageDesktop"+(testing?"Test":""),out first)){
            if(!first){MessageBox.Show("声境已运行，请在任务栏切回工作区。","声境");return 0;}
            try{
                Directory.CreateDirectory(At("runs/show"));
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                CoreWebView2Environment.SetLoaderDllFolderPath(At("desktop/runtime"));
                using(var window=new StageWindow()){Application.Run(window);}
            }catch(Exception e){Error(e);}
        }
        return exitCode;
    }
    static void Error(Exception e){
        exitCode=1;
        try{File.WriteAllText(At("runs/show/desktop-error.log"),e.ToString());}catch{}
        if(!testing)MessageBox.Show(e.Message,"声境 · 启动提示",MessageBoxButtons.OK,MessageBoxIcon.Warning);
    }
    StageWindow(){
        Text="声境   ·   VoiceStage";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition=FormStartPosition.CenterScreen;
        MinimumSize=new Size(850,540);
        BackColor=Color.FromArgb(246,247,251);
        ClientSize=new Size(1360,765);
        if(testing){ShowInTaskbar=false;StartPosition=FormStartPosition.Manual;Location=new Point(-12000,-12000);}
        else WindowState=FormWindowState.Maximized;
        browser.Dock=DockStyle.Fill;
        browser.DefaultBackgroundColor=BackColor;
        Controls.Add(browser);
        var splash=new Label{Text="正在打开本地工作区…",Dock=DockStyle.Fill,Font=new Font("Microsoft YaHei",12),TextAlign=ContentAlignment.MiddleCenter,ForeColor=Color.FromArgb(77,84,109)};
        Controls.Add(splash);splash.BringToFront();
        Shown+=async delegate{
            try{
                await EnsureService();
                if(IsDisposed)return;
                string cache=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"VoiceStage",testing?"Test":"WebView");
                var environment=await CoreWebView2Environment.CreateAsync(null,cache);
                await browser.EnsureCoreWebView2Async(environment);
                var core=browser.CoreWebView2;
                core.Settings.IsStatusBarEnabled=false;
                core.Settings.IsZoomControlEnabled=false;
                core.Settings.AreDefaultContextMenusEnabled=false;
                core.Settings.IsSwipeNavigationEnabled=false;
                core.WebMessageReceived+=delegate(object o,CoreWebView2WebMessageReceivedEventArgs e){
                    Uri senderPage;
                    if(Uri.TryCreate(e.Source,UriKind.Absolute,out senderPage) && senderPage.GetLeftPart(UriPartial.Path)==Url && e.WebMessageAsJson.StartsWith("\"pc:")){
                        string msg=e.TryGetWebMessageAsString().Substring(3);
                        if(!testing || msg=="hello" || msg=="normal" || msg=="unpin")Computer(msg);
                        return;
                    }
                    if(testing||!Uri.TryCreate(e.Source,UriKind.Absolute,out senderPage)
                       ||(senderPage.GetLeftPart(UriPartial.Path)!=Url && senderPage.GetLeftPart(UriPartial.Path)!=Url+"show.html")
                       ||e.WebMessageAsJson!="\"pair\"")return;
                    // Only the explicit pairing action starts the existing, separate pairing page.
                    try{
                        var pair=new ProcessStartInfo(At(".venv/Scripts/python.exe"),"-u start_pair.py");
                        pair.WorkingDirectory=Root;
                        pair.UseShellExecute=false;pair.CreateNoWindow=true;pair.WindowStyle=ProcessWindowStyle.Hidden;
                        pair.EnvironmentVariables.Remove("NO_BROWSER");
                        pair.EnvironmentVariables["PYTHONUTF8"]="1";
                        using(var p=Process.Start(pair)){}
                    }catch(Exception err){MessageBox.Show(err.Message,"公网配对");}
                };
                core.NavigationStarting+=delegate(object o,CoreWebView2NavigationStartingEventArgs e){
                    if(!e.Uri.StartsWith(Url,StringComparison.OrdinalIgnoreCase))e.Cancel=true;
                };
                core.NewWindowRequested+=async delegate(object o,CoreWebView2NewWindowRequestedEventArgs e){
                    e.Handled=true;
                    string url=e.Uri;
                    if(url!=Url+"voice-compare" && url!=Url+"qwen-compare")return;
                    var child=new Form{Text="声境  ·  音色对比",Icon=Icon,Width=1100,Height=800,StartPosition=FormStartPosition.CenterParent};
                    var compare=new WebView2{Dock=DockStyle.Fill};
                    child.Controls.Add(compare);
                    child.Show(this);
                    try{
                        await compare.EnsureCoreWebView2Async(environment);
                        if(child.IsDisposed)return;
                        compare.CoreWebView2.NavigationStarting+=delegate(object a,CoreWebView2NavigationStartingEventArgs nav){
                            if(!nav.Uri.StartsWith(Url,StringComparison.OrdinalIgnoreCase))nav.Cancel=true;
                        };
                        compare.CoreWebView2.Navigate(url);
                    }catch(Exception err){if(!child.IsDisposed){child.Close();MessageBox.Show(err.Message,"音色对比");}}
                };
                core.DocumentTitleChanged+=delegate{Text=core.DocumentTitle+"   |   VoiceStage";};
                core.ContainsFullScreenElementChanged+=delegate{
                    if(core.ContainsFullScreenElement){
                        savedState=WindowState;savedBounds=Bounds;
                        WindowState=FormWindowState.Normal;FormBorderStyle=FormBorderStyle.None;
                        Bounds=Screen.FromControl(this).Bounds;
                    }else{
                        FormBorderStyle=FormBorderStyle.Sizable;Bounds=savedBounds;WindowState=savedState;
                    }
                };
                bool checkedOnce=false;
                core.NavigationCompleted+=async delegate(object sender,CoreWebView2NavigationCompletedEventArgs e){
                    if(!e.IsSuccess){if(!IsDisposed){Error(new Exception("页面未能加载，请确认本机声台服务正常。"));Close();}return;}
                    splash.Visible=false;
                    if(!testing||checkedOnce)return;
                    checkedOnce=true;
                    try{
                        using(var check=Grammar()){if(check.Grammars.Count!=1)throw new Exception("grammar");}
                        await Task.Delay(1700);
                        await core.ExecuteScriptAsync("document.querySelector('#pcVoice').checked=false;document.querySelector('#pcInput').value='取消置顶';document.querySelector('#pcGo').click()");
                        await Task.Delay(450);
                        var reply=await core.ExecuteScriptAsync("document.querySelector('#pcReply').textContent");
                        if(!reply.Contains("已取消窗口置顶"))throw new Exception("Desktop bridge: "+reply);
                        await core.ExecuteScriptAsync("document.querySelector('#pcVoice').checked=true;document.querySelector('#pcInput').value=''");
                        string result=await core.ExecuteScriptAsync("({title:document.title,active:document.body.dataset.route,desktop:!!window.chrome.webview,engine:document.querySelector('#ttsEngine')?.textContent,library:document.querySelectorAll('#recents .soundRow').length})");
                        Directory.CreateDirectory(At("runs/workspace"));
                        File.WriteAllText(At("runs/workspace/desktop-test.json"),result);
                        using(var f=File.Create(At("runs/workspace/desktop.png")))await core.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
                        if(!result.Contains("首页")||!result.Contains("\"active\":\"home\""))exitCode=2;
                    }catch(Exception err){Error(err);}
                    Close();
                };
                core.Navigate(Url+"#home");
            }catch(Exception err){if(!IsDisposed){Error(err);Close();}}
        };
        FormClosed+=delegate{
            if(mic!=null){mic.Dispose();mic=null;}
            browser.Dispose();
            if(ownService!=null){
                try{ownService.StandardInput.Close();}catch(IOException){}
                ownService.Dispose();
            }
        };
    }
    async Task<bool> Check(){
        var req=(HttpWebRequest)WebRequest.Create(Url+"api/info");
        req.Proxy=null;
        try{
            using(var timeout=new CancellationTokenSource(1800))
            using(timeout.Token.Register(req.Abort))
            using(var res=await req.GetResponseAsync())
            using(var reader=new StreamReader(res.GetResponseStream())){
                var data=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(await reader.ReadToEndAsync());
                if(data.ContainsKey("app")&&String.Equals(data["app"],"VoiceStage"))return true;
                throw new Exception("端口 8768 已由其他应用占用。");
            }
        }catch(WebException e){
            if(e.Response!=null)throw new Exception("无法连接声台，请检查本机端口 8768。");
            return false;
        }
    }
    async Task EnsureService(){
        if(await Check()||IsDisposed)return;
        if(!File.Exists(At(".venv/Scripts/python.exe"))||!File.Exists(At("web/show.html")))
            throw new Exception("请将声境.exe 留在完整项目目录中，并确认 Python 环境和模型文件存在。");
        var ps=new ProcessStartInfo(At(".venv/Scripts/python.exe"),"-u desktop_host.py");
        ps.WorkingDirectory=Root;
        ps.UseShellExecute=false;ps.CreateNoWindow=true;ps.WindowStyle=ProcessWindowStyle.Hidden;
        ps.RedirectStandardInput=true;
        ps.EnvironmentVariables["PYTHONUTF8"]="1";
        ownService=Process.Start(ps);
        for(int i=0;i<65&&!IsDisposed;i++){
            await Task.Delay(350);
            if(await Check()||IsDisposed)return;
            if(ownService.HasExited)break;
        }
        throw new Exception("模型服务未启动。请检查项目目录下的 runs/show/desktop-service.log。");
    }
}
