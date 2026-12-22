# 中文指令识别实验

## 录完前八轮就能开始

在项目文件夹打开 PowerShell。指令共 24 条，前 7 轮用于训练，第 8 轮用于选模型。此处只读取这 192 条指令。录音均为 16 kHz 单声道 16 位 PCM。音色克隆的录音由另一套程序处理。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py experiment.py suite --out runs/day2
```

程序顺序执行原始模型 V0、清晰语音微调 V1、加噪微调 V2。两次微调各自从相同的本机 Whisper Tiny 基础权重开始。所有模型都用相同的指令词表、相同的解码方式和验证集。结果保存在本机，不会自动覆盖现用模型。再次执行请换一个新的输出目录。

- `comparison.csv` 汇总各版本的原始整句正确数、字错率、指令匹配正确数及推理耗时。
- `v1`、`v2` 内有 `inputs.json`、`run.json`、`loss.csv`、`best_epoch.txt` 和 `best` 权重。记录每轮训练损失、原始验证损失、5 dB 验证损失和训练时长。保存两项验证损失平均值最低的一轮。
- `v0_val`、`v1_val` 和 `v2_val` 内的 `predictions.csv` 有每条音频的标签、转写、匹配方式和耗时，`summary.json` 含权重指纹、词表、种子及汇总。
- `recommended.txt` 只在 V1、V2 中选。先比较各条件下的原始正确率距对应阈值的最小差值，再比较各条件差值总和，最后比较字错率。即使两个模型都未达标，也会给出较优模型。请先看明细，确认失败集中在哪几条。

训练默认 5 轮，批量 4，AdamW 学习率 0.00002，仅更新最后一个编码块和最后一个解码块。输入标签的前缀依次为起始符、中文、转写、不生成时间戳。V2 的训练语音有 60% 概率混入 0~9 dB 白噪声。训练参数和实际更新的层名写入 `run.json`。可用 `--epochs`、`--batch`、`--lr`、`--seed` 调整。默认种子 42，不同硬件和依赖版本的浮点结果可能不同。

## 单独跑对照实验

```powershell
& $py experiment.py train --noise --epochs 5 --out runs/another
& $py experiment.py eval --model runs/another/best --out runs/another_val
& $py experiment.py eval --model runs/another/best --no-context --out runs/another_val_without_vocab
```

电脑主控和评测默认把完整的 24 条指令按固定顺序提供给解码器。每条录音都用同一个提示，程序不会查阅正确答案来缩小候选范围。加 `--no-context` 可以对照无提示时的表现。

`accuracy` 要求转简体、去标点和空格后整句完全正确。`cer` 为总编辑距离除以参考文本的总字数。`command_accuracy` 另计整句同音且声调完全相同、候选唯一的匹配结果。例如转写“下一夜”仍在原始识别中记错，只在指令匹配中记为“下一页”。请分别报告这两个指标。不要误把同音修正当作模型性能提升。

## 检查误触发

解码前先用 20 ms 帧的能量变化和频谱形状过滤静音、短脉冲、纯音和均匀白噪声。解码后必须整句匹配才允许执行，包含指令的长句不做关键词截取。提示词和微调都可能使模型对无关语音过于敏感。单独录制安静房间、走廊人声、敲键盘声、谈话和否定句，例如“不要下一页”。每条 0.3~15 秒，单独保存到 `negative/val`。请勿混入原始指令集。

```powershell
$chosen = Get-Content -Raw -Encoding UTF8 runs/day2/recommended.txt
& $py experiment.py reject --model $chosen --data negative/val --out runs/negative_val
& $py experiment.py reject --model $chosen --data negative/val --no-context --out runs/negative_no_vocab
```

`rejections.csv` 写出每条录音可能触发的指令，此模式不连接真实设备。错误触发率为触发次数除以无指令样本数。出现误触发时，先比较有无词表提示的差异，再调整方案。上线前另用新录音复查。自动测试覆盖部分典型错误，不能保证陌生语音都能被拒绝。

## 冻结模型后再跑独立测试

第 9、10 轮共 48 条语音留作独立测试，尽量在不同时间录制。默认测原始录音、5 dB、0 dB。每种噪声条件单独计分，不能把它们混在一起算。原始录音目标 48/48，每种低信噪比条件目标至少 39/48。

```powershell
& $py experiment.py eval --model $chosen --split test --out runs/final_test
```

需要加测教室、风扇等环境噪声时，事先准备无目标指令的独立背景声文件，在上面的命令末尾加 `--noise-dir noise/test`。每个文件都按 5 dB 和 0 dB 分别测试。短噪声会循环使用，建议用比指令更长的背景声。若验证时也加测环境噪声，请另取不同的录音。信噪比取整个片段的信号均方根值与噪声均方根值之比的常用对数乘 20，包含首尾静音。混音后统一缩放防止截幅。相同种子、集合和录音编号会选取相同噪声段，支持跨版本对照。

输入清单记录 WAV 和波形的 SHA-256。若采集记录与文件不一致、同批出现完全相同的波形，或测试录音与当前微调模型训练样本完全相同，程序会中止。散列只能发现完全重复，不能发现同一条语音经裁剪、重采样或加噪产生的变体，采集时仍要独立重录。

## 部署与检查

关闭主控。首次部署前确认没有同名文件夹。若已有 `models/asr`，请先保留旧模型，再部署新版。

```powershell
if (Test-Path models/asr) { throw "请先备份旧模型，避免覆盖。" }
Copy-Item -Recurse -LiteralPath $chosen -Destination models/asr
& $py -m unittest -v test_asr
```

重新启动主控后确认它加载了微调权重，实测翻页和计时联动。CSV 的 `asr_ms` 仅包括识别过程。报告中的 3 秒系统延时还应包括设备执行和合成播报，结合录屏检查。开发时的合成样本和测试脚本不计入个人录音成绩。
