"""可选的本机合成预热，只请求试听接口，绝不发送设备操作。"""
import io
import json
import time
import urllib.request
import wave

SAMPLES = {
    '轻快':['已开始','第1页','已继续','展示结束'],
    '自然':['第2页','第3页','第4页','第5页','第6页','第1页','开始计时','已暂停',
          '继续计时','已重置','已关闭课件','已设为1分钟','已设为3分钟','已设为5分钟'],
    '提醒':['手机未连接','平板未连接'],
}


def main():
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url='http://127.0.0.1:8768/api/'
    info=json.load(client.open(url+'info'))
    if 'Qwen3-TTS' not in info['speaker']:
        raise SystemExit('请先启动新版声台并等待千问加载完成')
    for style,phrases in SAMPLES.items():
        for text in phrases:
            t=time.monotonic()
            buf=client.open(url+'audition',data=json.dumps(dict(style=style,text=text)).encode(),timeout=60).read()
            with wave.open(io.BytesIO(buf)) as f:
                assert f.getframerate()==24000 and f.getnframes()>2400
                print(text,round(time.monotonic()-t,3),round(f.getnframes()/24000,2),flush=True)


if __name__=='__main__':
    main()
