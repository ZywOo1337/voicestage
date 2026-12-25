const bridge=window.chrome?.webview
 const localActions=new Map(Object.entries({
   打开计算器:'calc',打开记事本:'notes',打开课程报告:'report',最大化窗口:'max',还原窗口:'normal',窗口置顶:'pin',取消置顶:'unpin'
 }))
 const scenes=['准备一分钟演讲','准备三分钟演讲','准备五分钟演讲']
 let connected=false,waiting=null,replyAudio=null
 function deviceState(id,up,label){
   const el=$(id)
   el.dataset.up=String(up)
   el.textContent=label
 }
 function assistantInfo(m){
   for(const role of ['pad','phone']){
     const up=!!m?.online.includes(role)
     deviceState(role==='pad'?'pcPad':'pcPhone',up,up?m.states[role]||'已连接':'未连接')
   }
 }
 function notifyPC(text,failed=false){
   $('pcReply').textContent=text
   $('pcReply').dataset.error=String(failed)
 }
 function nativeCall(action){
   if(!connected)throw Error('请用新版声境.exe 打开，浏览器不能控制电脑。')
   return new Promise((resolve,reject)=>{
     const timer=setTimeout(()=>{
       waiting=null
       if(action==='listen')bridge.postMessage('pc:cancel')
       reject(Error('电脑未及时回复，请重试。'))
     },action==='listen'?12000:5000)
     waiting={action,finish(value,failed){
       clearTimeout(timer);waiting=null
       if(failed)reject(Error(value));else resolve(value)
     }}
     bridge.postMessage('pc:'+action)
   })
 }
 if(bridge){
   bridge.addEventListener('message',e=>{
     if(typeof e.data!=='string'||!e.data.startsWith('pc:'))return
     const msg=e.data.slice(3)
     if(msg==='ready'){
       connected=true;$('pcMic').disabled=false
       deviceState('pcStatus',true,'可控制')
       notifyPC('点「说话」后说一句口令，或直接点击上方快捷操作。')
     }else if(waiting){
       if(msg==='listening')notifyPC('正在听，请说一句口令…')
       if(msg.startsWith('error:'))waiting.finish(msg.slice(6),true)
       else if(msg==='ok:'+waiting.action)waiting.finish(msg)
       else if(waiting.action==='listen'&&msg.startsWith('heard:'))waiting.finish(msg.slice(6))
     }
   })
   bridge.postMessage('pc:hello')
 }
 function quietPC(){
   if(replyAudio){replyAudio.pause();URL.revokeObjectURL(replyAudio.src);replyAudio=null}
 }
 $('pcVoice').onchange=quietPC
 async function replyPC(label,text,spoken=text){
   const line=label+' · '+text
   notifyPC(line)
   if(!$('pcVoice').checked||!ready)return
   notifyPC(line+'　正在合成…')
   try{
     const resp=await fetch('/api/audition',{method:'POST',body:JSON.stringify({text:spoken,style:'自然',live:true}),signal:AbortSignal.timeout(12000)})
     if(!resp.ok)throw Error()
     notifyPC(line)
     if(!$('pcVoice').checked)return
     const sound=replyAudio=new Audio(URL.createObjectURL(await resp.blob()))
     sound.onended=()=>{if(sound===replyAudio)quietPC()}
     await sound.play()
   }catch{quietPC();notifyPC(line+'　语音回复暂不可用。')}
 }
 async function runPC(input){
   if(active||busy||job)return notifyPC('请先结束当前操作。',true)
   busy=true;closePlayer();quietPC();stopPlayback()
   $('pcGo').disabled=true
   let progress=''
   try{
     if(input===null){
       notifyPC('正在打开麦克风…')
       input=await nativeCall('listen')
     }
     $('pcInput').value=input
     const name=input.replace(/[\s，。？！,!?]/g,'').replace(/^(请)?(帮我)?/,'').replace(/一下/,'').replace(/[135]/g,n=>({1:'一',3:'三',5:'五'})[n])
     if(name==='现在几点'){
       const now=new Date()
       return await replyPC(name,'现在是'+now.getHours()+'点'+now.getMinutes()+'分。')
     }
     if(localActions.has(name)){
       await nativeCall(localActions.get(name))
       return await replyPC(name,({打开计算器:'已请求打开计算器',打开记事本:'已请求打开记事本',打开课程报告:'已请求打开课程报告',最大化窗口:'声境窗口已最大化',还原窗口:'声境窗口已还原',窗口置顶:'声境窗口已置顶',取消置顶:'已取消窗口置顶'})[name])
     }
     const scene=scenes.indexOf(name)
     const command=cmds.find(c=>c.name===name)
     if(scene<0&&!command)throw Error('未匹配口令，请查看「全部口令」。')
     if(practicing)throw Error('请先在课堂控制退出预演，再操作真机。')
     const send=id=>api('run',{id,mode:'live'})
     if(scene>=0){
       if(!connected)throw Error('三端准备需要新版桌面客户端。')
       const current=await api('info')
       if(!['phone','pad'].every(k=>current.online.includes(k)))throw Error('请先连接 iPhone 和 iPad，未执行准备操作。')
       if(!current.states.phone)throw Error('正在等待手机回传计时状态，请稍后重试。')
       if(/计时中|暂停/.test(current.states.phone))throw Error('计时尚未结束，请先确认并重置计时。')
       const pad=await send(0)
       if(!pad.ok)throw Error(pad.text)
       progress='平板已打开课件。'
       const phone=await send(15+scene)
       if(!phone.ok)throw Error(phone.text)
       progress+='手机已设为'+name.slice(2,5)+'。'
       await nativeCall('max')
       await replyPC(name,progress+'电脑窗口已最大化，等待开始。','课件已打开，'+name.slice(2,5)+'倒计时已就绪。')
     }else{
       const result=await send(command.id)
       if(!result.ok)throw Error(result.text)
       await replyPC(name,result.text,result.spoken||result.text)
     }
   }catch(e){notifyPC(progress+e.message,true)}
   finally{busy=false;$('pcGo').disabled=false;status()}
 }
 $('pcForm').onsubmit=e=>{e.preventDefault();runPC($('pcInput').value)}
 $('pcMic').onclick=()=>waiting?.action==='listen'?bridge.postMessage('pc:cancel'):runPC(null)
 for(const btn of $all('.pcShort button:not(#pcAll)'))btn.onclick=()=>runPC(btn.textContent)
 $('pcClose').onclick=()=>$('pcMenu').close()
 $('pcAll').onclick=()=>{
   const list=$('pcList')
   list.replaceChildren()
   for(const [group,names] of [['本机',[...localActions.keys(),'现在几点']],['三端准备（打开课件并重新设置计时）',scenes],...[...new Set(cmds.map(c=>c.group))].map(g=>[g,cmds.filter(c=>c.group===g).map(c=>c.name)])]){
     make('b',list,group)
     const row=make('div',list)
     for(const name of names)make('button',row,name).onclick=()=>{
       $('pcInput').value=name;$('pcMenu').close();$('pcInput').focus()
     }
   }
   $('pcMenu').showModal()
 }
