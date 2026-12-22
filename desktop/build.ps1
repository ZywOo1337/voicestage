param([string]$OutputName='声境.exe',[switch]$LoopbackTest)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path $PSScriptRoot)
Add-Type -AssemblyName System.Drawing
# Rounded app glyph with seven audio bars. Render once at 256px for Windows.
$bm = [System.Drawing.Bitmap]::new(256,256)
$g = [System.Drawing.Graphics]::FromImage($bm)
$g.SmoothingMode = 'AntiAlias'
$shape=[System.Drawing.Drawing2D.GraphicsPath]::new()
$shape.AddArc(2,2,114,114,180,90)
$shape.AddArc(140,2,114,114,270,90)
$shape.AddArc(140,140,114,114,0,90)
$shape.AddArc(2,140,114,114,90,90)
$shape.CloseFigure()
$g.FillPath([System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(14,17,28)),$shape)
$tones=@('#45d9ff','#53caff','#65afff','#8c91ff','#ac87ff','#d398fc','#eca9ff')
$sizes=@(28,76,121,164,95,62,26)
for($i=0;$i -lt 7;$i++){
    $pen=[System.Drawing.Pen]::new([System.Drawing.ColorTranslator]::FromHtml($tones[$i]),17)
    $pen.StartCap='Round'
    $pen.EndCap='Round'
    $x=47+$i*27
    $g.DrawLine($pen,$x,128-$sizes[$i]/2,$x,128+$sizes[$i]/2)
    $pen.Dispose()
}
$mem=[System.IO.MemoryStream]::new()
$bm.Save($mem,[System.Drawing.Imaging.ImageFormat]::Png)
$writer=[System.IO.BinaryWriter]::new([System.IO.File]::Create((Join-Path $PSScriptRoot 'app.ico')))
$writer.Write([byte[]](0,0,1,0,1,0,0,0,0,0,1,0,32,0))
$writer.Write([int]$mem.Length)
$writer.Write([int]22)
$writer.Write($mem.ToArray())
$writer.Dispose()
$g.Dispose()
$bm.Dispose()
$mem.Dispose()
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$wpf=Join-Path (Split-Path $compiler) 'WPF'
$files=Get-ChildItem desktop/native -Filter *.cs | Select-Object -ExpandProperty FullName
$options=@()
if($LoopbackTest){$OutputName='VoiceStageLocalTest.exe';$options+= '/define:LOOPBACK_TEST'}
& $compiler @options /nologo /codepage:65001 /target:winexe /platform:x64 /optimize+ /win32icon:desktop\app.ico /out:$OutputName /lib:$wpf /reference:WindowsBase.dll,PresentationCore.dll,PresentationFramework.dll,System.Xaml.dll,System.Speech.dll,System.Net.Http.dll,System.Web.Extensions.dll /resource:desktop\native\Shell.xaml,Shell.xaml $files
if($LASTEXITCODE){throw '编译失败'}

