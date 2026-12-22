/* === Paired view. This script has neither microphone access nor a synthesis endpoint. === */
window.makeStageReceiver=(isPad,send)=>{
  const host=document.createElement('div')
  document.body.append(host)
  const root=host.attachShadow({mode:'open'})
  let view,s,queued=0,playKey='',localSeek=null
  const fire=(name,value)=>{
    if(name==='resume')name='toggle'
    if(name==='noise'||name==='seek'){
      // Give the tablet immediate cursor feedback, including during network latency.
      if(name==='seek'&&isPad){
        localSeek={position:value,prior:localSeek?.prior??s.pos}
        s.pos=value
        view.update(s)
      }
      clearTimeout(queued)
      queued=setTimeout(()=>send({name,value}),130)
    }else send({name,value})
  }
  if(isPad){
    root.innerHTML='<style>'+style+'</style>'+template
    view=mount(root,true,fire)
  }else{
    root.innerHTML='<style>'+phoneCss+'</style>'+phoneHtml
    const $=id=>root.getElementById(id)
    $('tray').onclick=()=>{$('form').hidden=!$('form').hidden}
    $('prev').onclick=()=>send({name:'prev'})
    $('next').onclick=()=>send({name:'next'})
    $('snr').oninput=e=>{$('db').textContent=e.target.value+' dB';fire('noise',+e.target.value)}
    $('form').onsubmit=e=>{
      e.preventDefault()
      const value=$('words').value.trim()
      if(value){send({name:'phrase',value});$('ack').textContent='已提交，等待电脑确认'}
    }
    view={update(data){
      $('tray').textContent='声境　'+(data.page+1)+' / 6　·　互动'
      $('title').textContent=names[data.page]
      $('db').textContent=data.snr+' dB'
      if(root.activeElement!==$('snr'))$('snr').value=data.snr
      if(data.line===$('words').value.trim())$('ack').textContent='电脑已收到'
    },stop(){}}
  }
  function state(){
    return '声境 · '+(s.closed?'展示结束':(s.rest?'休息中 · ':'')+'第'+(s.page+1)+'页 · '+names[s.page])
  }
  return {
    state,update(data){
      if(data.page!==1||data.pos!==localSeek?.prior)localSeek=null
      if(localSeek)data.pos=localSeek.position
      s=data
      if(data.playing&&data.playKey!==playKey){
        playKey=data.playKey;this.start=performance.now()-(data.elapsed||0)
      }
      data.playStart=this.start
      view.update(data)
    },
    act(action){
      const err=move(s,action)
      view.update(s)
      return {ok:!err,text:err||state().slice(5),state:state()}
    },
    close(){clearTimeout(queued);view.stop();host.remove()}
  }
}
