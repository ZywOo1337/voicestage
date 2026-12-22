"""Regenerate course evidence plots from saved measurements, using Python 3.12."""
import sys,json,csv
from pathlib import Path
sys.path.insert(0,'report/lib')
import numpy as np
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt
mpl.rcParams.update({'font.family':['Times New Roman','SimSun'],'axes.unicode_minus':False,
 'font.size':11,'axes.linewidth':.8,'lines.linewidth':1.3,'xtick.direction':'in','ytick.direction':'in',
 'legend.frameon':False,'legend.fontsize':10,'hatch.linewidth':.65,'axes.spines.right':False,'axes.spines.top':False})
def save(name):
    for fmt in ['png','pdf']:
        plt.savefig(Path('runs/adaptive01')/(name+'.'+fmt),dpi=240,facecolor='white',bbox_inches='tight',pad_inches=.11)
    plt.close()
def read(file):
    with open(file,encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def count(rows,db,kind,baseline):
    data=[r for r in rows if r['snr']==str(db) and (r['noise']==kind if baseline else r['kind']=='paired-'+kind)]
    assert len(data)==48
    return sum(int(r['ok']) if baseline else r['expected']==r['raw'] for r in data)
def noise():
    rows=[read(p) for p in ['report21/matched.csv','runs/low01/check.csv','runs/adaptive01/check.csv']]
    fig,axes=plt.subplots(1,2,figsize=(9.1,3.2),sharey=True)
    for j,(kind,ax) in enumerate(zip(('white','low'),axes)):
        ax.set_axisbelow(True)
        ax.grid(axis='y',color='#dedede',lw=.5)
        ax.axhline(80,color='black',ls='--',lw=.95,zorder=4)
        for i,(label,color,hatch) in enumerate([('原强噪声模型','white','////'),('低频增强','0.87','\\\\'),('自适应降噪','0.32','')]):
            n=[count(rows[i],db,kind,i==0) for db in (0,-3,-6)]
            b=ax.bar(np.arange(3)+(i-1)*.258,np.asarray(n)/48*100,.236,color=color,edgecolor='black',lw=.8,hatch=hatch,label=label)
            ax.bar_label(b,labels=[str(k) for k in n],fontsize=9,padding=2)
        ax.set_xticks(range(3),['0','−3','−6'])
        ax.set_yticks(range(0,101,20));ax.set_ylim(0,110)
        ax.set_xlabel('信噪比 / dB')
        ax.set_title(['(a)  白噪声','(b)  低通噪声'][j],pad=7)
    axes[0].set_ylabel('整句正确率 / %')
    fig.legend(*axes[0].get_legend_handles_labels(),loc='upper center',bbox_to_anchor=(.51,1.135),ncol=3)
    fig.text(.5,-.10,'每组使用相同的 48 段留出录音。柱顶数字为正确句数，虚线为 80% 考核线。',ha='center',fontsize=10)
    fig.subplots_adjust(wspace=.12)
    save('同源噪声识别对照')

def latency():
    rows=json.loads(Path('runs/delay_jitter02/summary.json').read_text('utf8'))['rows']
    assert len(rows)==24
    x=np.arange(1,25)
    fig,ax=plt.subplots(figsize=(8.8,3.15))
    ax.set_axisbelow(True)
    ax.grid(axis='y',lw=.6,color='#dedede')
    ax.axhline(3,ls='--',color='#aa3c28',lw=1.2)
    for k,c,label,m in [('start','#184b8a','提交录音至播放器起播','o'),('rtt','#008475','设备往返时间','s'),('pcm','#ad6229','生成首段语音','^')]:
        y=[r[k]/1000 for r in rows]
        ax.plot(x,y,'-',color=c,label=label,marker=m,ms=4.4)
    ax.set_xticks([1,4,8,12,16,20,24])
    ax.set_xlim(.6,24.5);ax.set_ylim(0,max(3.24,max(r['start'] for r in rows)/1000+.15))
    ax.set_xlabel('测试顺序');ax.set_ylabel('用时 / s')
    ax.legend(loc='lower center',bbox_to_anchor=(.5,1.01),ncol=3)
    fig.text(.5,-.105,'两端均在本机，模拟双向网络延迟波动。虚线为 3 秒考核线。',ha='center',fontsize=10)
    save('双终端延迟波动模拟')
if __name__=='__main__':
    noise()
    if Path('runs/delay_jitter02/summary.json').is_file():latency()
