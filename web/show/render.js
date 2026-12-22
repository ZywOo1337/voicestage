/* === Shared stage used by the speaker and paired display === */
const names=['声音的诞生','看见声音','噪声识别','学习我的声音','现场合成','三端联动']
const fill=(n)=>String(n).padStart(2,'0')
const clock=n=>fill(Math.floor(n/60))+':'+fill(n%60)
function initial(){
  return {page:0,view:0,pos:.44,snr:-5,source:'留出录音「下一页」',signal:example,train:training,
    status:'',line:'让我的声音，读一句你写的话。',out:[],trace:'',words:[],compare:'',peaks:[],caption:'',timer:'',clock:'',devices:[],titles:{}}
}
function move(s,action){
  if(action==='finish'||action==='close'){s.closed=true;s.rest=false;return}
  if(action==='break'){s.rest=true;return}
  if(action==='return'){s.rest=false;s.closed=false;return}
  const page={open:0,begin:0,first:0,last:5,summary:5,wave:1,spectrum:1,next:s.page+1,prev:s.page-1}[action]
  if(page==null)return
  if(s.closed&&['next','prev'].includes(action))return '展示未打开'
  if(page<0||page>5)return page<0?'已是开场':'已是最后一幕'
  if(action==='wave'||action==='spectrum')s.view=Number(action==='spectrum')
  s.closed=false;s.rest=false;s.page=page
}
function mount(root,remote,emit){
  const $=id=>root.getElementById(id),all=q=>[...root.querySelectorAll(q)]
  const stage=$('stage'),viewport=root.querySelector('.deck-viewport')
  const slides=all('.slide'),ctx=id=>$(id).getContext('2d')
  const calm=matchMedia('(prefers-reduced-motion: reduce)').matches
  let s,frame=0,tick=0,oldGram='',gram='',lastPage=-1,swipe,scroll=0
  if(remote)stage.classList.add('remote')
  function resize(){
    const w=viewport.clientWidth,h=viewport.clientHeight,k=Math.min(w/1920,h/1080)
    stage.style.transform='translate('+((w-1920*k)/2)+'px,'+((h-1080*k)/2)+'px) scale('+k+')'
  }
  const ro=new ResizeObserver(resize)
  ro.observe(viewport);resize()
  names.forEach((name,i)=>{
    const btn=document.createElement('button')
    btn.dataset.go='jump';btn.dataset.v=i;btn.title=name
    btn.setAttribute('aria-label',name);$('steps').append(btn)
  })
  root.addEventListener('click',e=>{
    const b=e.target.closest('[data-go]')
    if(b&&!b.disabled)emit(b.dataset.go,Number(b.dataset.v))
  })
  $('snr').oninput=e=>emit('noise',+e.target.value)
  $('signal').onpointerdown=e=>{e.target.setPointerCapture(e.pointerId);seek(e)}
  $('signal').onpointermove=e=>{if(e.target.hasPointerCapture(e.pointerId))seek(e)}
  function seek(e){
    const r=$('signal').getBoundingClientRect()
    emit('seek',Math.max(0,Math.min(.999,(e.clientX-r.left)/r.width)))
  }
  viewport.addEventListener('touchstart',e=>{
    swipe=!e.target.closest('button,a,input,select,form,#signal,[contenteditable=true]')&&e.touches.length===1?e.touches[0]:null
  },{passive:true})
  viewport.addEventListener('touchend',e=>{
    if(!swipe)return
    const dx=e.changedTouches[0].clientX-swipe.clientX,dy=e.changedTouches[0].clientY-swipe.clientY
    if(Math.abs(dx)>55&&Math.abs(dx)>Math.abs(dy)*1.5)emit(dx>0?'prev':'next')
    swipe=null
  },{passive:true})
  viewport.addEventListener('wheel',e=>{
    if(Math.abs(e.deltaY)>30&&performance.now()-scroll>900&&!e.target.closest('input,select')){
      emit(e.deltaY>0?'next':'prev');scroll=performance.now()
    }
  },{passive:true})
  /* === Flowing lines. The opening is decorative until a sample is captured. === */
  const tau=2*Math.PI
  function gradient(c,w,colors){
    const g=c.createLinearGradient(0,0,w,0)
    colors.forEach((col,i)=>g.addColorStop(i/(colors.length-1),col));return g
  }
  const blue=['#1969ee','#26dcff','#546aff','#8d50ff','#ea83ff']
  function ribbon(t){
    const c=ctx('silk'),a=s.mic?.length?s.mic:s.outLive
    c.clearRect(0,0,1920,1080)
    const g=gradient(c,1920,blue)
    const fade=calm?1:Math.min(1,(performance.now()-tick)/1150)
    c.globalCompositeOperation='lighter'
    const pulse=a?.length?Math.min(1,Math.max(...a)/170):0
    for(let k=0;k<2;k++){
      const lut=[]
      for(let i=0;i<=264;i++){
        const x=i/264,p=t*.63+Math.PI*2*x
        const env=Math.pow(Math.sin(Math.PI*x),1.48)*fade
        const amp=env*(1+pulse*.20)*(k?132:159)
        const strand=amp*Math.sin(9*x+t*.63+k*3.1)
        lut.push([x*1920,658+amp*.81*Math.sin(9.7*x-.6*t+k*2.6)+20*Math.sin(p*2),
          strand,amp*.6*Math.cos(14*x+t*.49+k*2.7),amp*.45*Math.sin(20*x-t*.65)+env*(a?.[Math.floor(x*a.length)]||0)*.55])
      }
      c.strokeStyle=g
      for(let j=0;j<60;j++){
        const v=j/59,f=2*v-1
        c.globalAlpha=.13+.27*Math.pow(Math.abs(f),5);c.lineWidth=j%18===0?1.85:1.1
        c.beginPath()
        for(const [x,y,b,d,u] of lut){
          const height=y-658+f*b+Math.sin(v*Math.PI)*d+f*f*u
          c.lineTo(x,665+195*Math.tanh(height/271))
        }
        c.stroke()
      }
    }
    c.globalAlpha=1;c.globalCompositeOperation='source-over'
    if(s.mic?.length){
      c.fillStyle='#d2eeff'
      s.mic.forEach((v,i)=>{
        const h=2+Math.sqrt(v/255)*241
        c.fillRect(643+i*10,665-h/2,5,h)
      })
    }
  }
  function halo(t){
    const c=ctx('halo');c.clearRect(0,0,1920,1080)
    c.globalCompositeOperation='lighter';c.strokeStyle=gradient(c,1920,blue)
    for(let k=0;k<56;k++){
      const u=k/55;c.beginPath();c.globalAlpha=.17+u*.13;c.lineWidth=1.6
      for(let i=0;i<=384;i++){
        const a=tau*i/384
        const r=368+46*Math.sin(a*4+t+u*4)+38*Math.sin(a*2-t*.48+u*4)+19*Math.sin(a*7+t*.4+u*3)
        c.lineTo(960+r*Math.cos(a)*1.17,516+r*Math.sin(a)*.91)
      }
      c.closePath();c.stroke()
    }
    c.globalAlpha=1;c.globalCompositeOperation='source-over'
  }
  function bars(c,arr,light=false,pos=-1){
    const w=c.canvas.width,h=c.canvas.height
    c.clearRect(0,0,w,h)
    if(!arr.length)return
    const step=w/arr.length,peak=Math.max(8,...arr)
    c.fillStyle=gradient(c,w,light?['#0978ea','#365cff','#8754e9']:blue)
    arr.forEach((v,i)=>{
      const l=2+.93*h*Math.pow(v/peak,.75)
      c.globalAlpha=pos>=0&&i/arr.length>pos?.35:1
      c.fillRect(i*step,(h-l)/2,Math.max(2,step*.67),l)
    })
    c.globalAlpha=1
  }
  function chart(){
    const c=ctx('signal'),w=1620,h=430
    const {signal:d,pos,view}=s
    if(!d)return
    if(oldGram!==d.gram){oldGram=d.gram;gram=atob(d.gram)}
    const idx=Math.floor(pos*144),spectrum=Array.from(gram.slice(idx*64,idx*64+64),v=>v.charCodeAt(0))
    all('#views button').forEach((el,i)=>el.classList.toggle('on',view===i))
    if(view===0)bars(c,d.peaks,true)
    if(view===1){
      c.clearRect(0,0,w,h)
      c.fillStyle=gradient(c,w,['#0766e8','#3487ff','#745af7'])
      spectrum.forEach((mag,i)=>c.fillRect(i*w/64,h,18,-Math.max(2,mag*h/255)))
    }
    if(view===2){
      const pal=['#070e24','#131c4b','#1b378a','#3150d7','#4769f3','#6394fc','#66cdfc','#97ebff','#c5f9ff','#fff']
      for(let i=0;i<144;i++)for(let k=0;k<64;k++){
        c.fillStyle=pal[Math.floor(gram.charCodeAt(i*64+k)/26)]
        c.fillRect(i*w/144,h-(k+1)*h/64,Math.ceil(w/144)+.5,Math.ceil(h/64)+.5)
      }
    }
    if(view!==1){c.fillStyle=view===2?'#fff':'#14192b';c.fillRect(w*pos,0,3,h)}
    $('axis').textContent=['振幅   /   拖动查看时间','频率   0 — 8 kHz   /   32 ms 窗','纵轴 0 — 8 kHz   /   亮度表示相对幅度'][view]
    const f=spectrum.indexOf(Math.max(...spectrum))*125
    $('point').textContent=(pos*(d.duration-.032)+.016).toFixed(3)+' s　 ·　 峰值频带 '+f+'–'+(f+125)+' Hz'
  }
  function loss(d){
    const c=ctx('loss')
    c.clearRect(0,0,1630,306)
    const rows=d.losses,x=i=>105+i*297
    const values=rows.flatMap(r=>[r.train,r.val]).filter(Number.isFinite)
    const lo=Math.floor(Math.min(...values)*10)/10-.05,hi=Math.ceil(Math.max(...values)*10)/10
    const y=v=>245-(v-lo)/(hi-lo)*213
    c.font='24px Manrope, StageHan, sans-serif';c.textAlign='center'
    for(let n=0;n<4;n++){
      const val=lo+n*(hi-lo)/3,p=y(val)
      c.fillStyle='#667282';c.fillText(val.toFixed(2),37,p+8)
      c.fillStyle='#dfe3ea';c.fillRect(96,p,1520,2)
    }
    for(const r of rows){
      c.fillStyle='#667282';c.fillText(r.epoch?'第 '+r.epoch+' 轮':'微调前',x(r.epoch),294)
    }
    for(const key of ['train','val']){
      c.strokeStyle=c.fillStyle=key==='val'?'#0769f2':'#949faf';c.lineWidth=6;c.lineJoin='round'
      c.beginPath()
      for(const r of rows)if(r[key]!=null)c.lineTo(x(r.epoch),y(r[key]))
      c.stroke()
      for(const r of rows)if(r[key]!=null){
        const best=key==='val'&&r.epoch===d.best
        c.beginPath();c.arc(x(r.epoch),y(r[key]),best?14:8,0,tau);c.fill()
        if(best)c.fillText(r.val.toFixed(4),x(r.epoch),y(r.val)-31)
      }
    }
  }

  let drawAt=0
  function draw(now){
    if(!stage.isConnected)return
    const t=calm?1:now/1000
    if(s.page===0)ribbon(t)
    if(s.page===5)halo(t)
    if(s.page===4){
      const n=s.playing?Math.min(1,(performance.now()-s.playStart)/s.playLength):-1
      if(s.out.length)bars(ctx('output'),s.out,false,n)
      else{
        const c=ctx('output')
        c.clearRect(0,0,1560,188);c.strokeStyle=gradient(c,1560,blue)
        for(let k=0;k<19;k++){
          c.lineWidth=1.5;c.globalAlpha=.65;c.beginPath()
          for(let i=0;i<=390;i++){
            const x=i/390,amp=Math.sin(x*Math.PI)**2*(s.rendering?84:50)
            c.lineTo(i*4,94+Math.sin(x*18+t*1.5+k/6)*amp)
          }
          c.stroke()
        }
        c.globalAlpha=1
      }
      $('quote').style.setProperty('--shine',(1-Math.max(0,n))*100+'%')
    }
  }
  function animate(now){
    if(now-drawAt>32){drawAt=now;draw(now)}
    if(!calm&&[0,4,5].includes(s.page)&&stage.isConnected)frame=requestAnimationFrame(animate)
  }
  function update(next){
    s=next
    const page=s.page,changed=lastPage!==page
    if(changed){
      tick=performance.now()
      const light=[1,3].includes(page)
      viewport.style.background=light?'#fbfbfd':'#030406'
      stage.classList.toggle('light',light)
      slides.forEach((el,i)=>{el.classList.toggle('active',i===page);el.inert=i!==page})
      all('#steps button').forEach((el,i)=>el.classList.toggle('on',i===page))
      $('topic').textContent=names[page];$('index').textContent=fill(page+1)+' / 06'
      lastPage=page
      cancelAnimationFrame(frame);animate(tick+33)
    }
    for(const el of all('[data-edit]')){
      if(!el.isContentEditable&&s.titles[el.dataset.edit])el.textContent=s.titles[el.dataset.edit]
    }
    $('curtain').hidden=!s.rest&&!s.closed
    $('curtainText').textContent=s.rest?'中场休息':'展示已结束'
    $('counter').textContent=s.clock||''
    $('info').textContent=s.caption||''
    if(page===1){
      $('sample').textContent=s.source+'　 ·　 16 kHz'+(s.signal?'　 ·　 '+s.signal.duration.toFixed(2)+' 秒':'')
      chart()
    }
    if(page===2){
      $('noiseSource').textContent=s.source+'　+　白噪声'
      $('snr').value=s.snr;$('db').textContent=s.snr+' dB'
      bars(ctx('noisy'),s.peaks)
      ;['before','after'].forEach((id,i)=>{
        const v=s.words[i]||'…';$(id).textContent=v;$(id).style.fontSize=(v.length>16?40:v.length>9?48:66)+'px'
      })
      $('compare').textContent=s.compare
    }
    if(page===3){
      const d=s.train
      $('base').textContent=d.base+'　 ·　 LoRA　 ·　 '+Math.floor(d.seconds/60)+' 分 '+d.seconds%60+' 秒'
      $('count').textContent=d.count;$('params').textContent=d.trainable.toLocaleString('en-US');$('epochs').textContent=d.epochs
      $('best').textContent='第 '+d.best+' 轮验证损失最低'
      loss(d)
    }
    if(page===4){
      $('quote').textContent=s.line
      $('quote').style.fontSize=(s.line.length>26?67:s.line.length>16?80:94)+'px'
      $('quote').classList.toggle('singing',!!s.playing)
      $('trace').textContent=s.status||s.trace
      $('say').textContent=s.playing||s.rendering?'停止':'合成并播放'
    }
    if(page===5){
      $('endClock').textContent=s.timer||'项目作者'
      $('endMode').textContent=s.cast?'多端演示':'VoiceStage'
      $('links').textContent=s.cast?'电脑　主控中\n平板　'+(s.devices.includes('pad')?'在线':'离线')+'\n手机　'+(s.devices.includes('phone')?'在线':'离线'):''
      root.querySelector('[data-go=timer]').textContent=s.running?'暂停计时':s.paused?'继续计时':'开始计时'
    }
    if(calm)draw(1200)
  }
  return {update,stop(){ro.disconnect();cancelAnimationFrame(frame)}}
}

