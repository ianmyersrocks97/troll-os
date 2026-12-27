// One local capture per explicit gesture. Never enable a continuous listener.
import {wav} from './speech-codec.mjs'
import {$,button} from './controls.mjs'

export async function pcm16(blob){
  if(!blob.size||blob.size>8*1024*1024)throw Error('Choose a short audio sample under 8 MiB.')
  const reader=new OfflineAudioContext(1,1,16000)
  const audio=await reader.decodeAudioData(await blob.arrayBuffer())
  if(audio.duration>30||audio.duration<.18)throw Error('Use between 0.2 and 30 seconds of speech.')
  const render=new OfflineAudioContext(1,Math.ceil(audio.duration*16000),16000)
  const input=render.createBufferSource()
  input.buffer=audio;input.connect(render.destination);input.start()
  return wav((await render.startRendering()).getChannelData(0))
}

export function attachSpeech(coordinator,runner){
  const prompt=$('command')
  let active=null,epoch=0,timer=null
  const toggle=button('Speak',e=>{if(e.isTrusted)startOrStop()})
  toggle.id='genieSpeak'
  toggle.setAttribute('aria-pressed','false')
  toggle.setAttribute('aria-label','Speak to Trollie on this device')
  if(coordinator.isKiosk?.()){
    // Microphone access and speech approval stay in the native dialog.
    const cancelInstall=coordinator.whenReady(()=>$('go').before(toggle))
    window.addEventListener('pagehide',cancelInstall,{once:true})
    return {cancel(){},toggle}
  }
  if(!coordinator.isLive())return {cancel(){},toggle}
  $('go').before(toggle)
  const say=text=>{$('response').textContent=text}
  const clean=session=>{
    session?.media?.getTracks().forEach(t=>t.stop())
    if(session!==active)return
    active=null;clearTimeout(timer)
    toggle.textContent='Speak'
    toggle.disabled=false
    toggle.setAttribute('aria-pressed','false')
    toggle.setAttribute('aria-label','Speak to Trollie on this device')
  }
  const cancel=()=>{
    ++epoch
    if(active?.recorder?.state==='recording')active.recorder.stop()
    clean(active)
  }
  async function transcribe(blob,token,generation){
    if(!generation)throw Error('This speech session closed. Try again.')
    const data=await pcm16(blob)
    if(epoch!==token)return
    const reply=await coordinator.voiceDraft(data,generation)
    if(epoch!==token)return
    const text=String(reply?.text||'').trim()
    if(!text)throw Error('I did not catch that. Try again or type the request.')
    if(/^(stop|cancel|pause)[.!?]?$/i.test(text)){
      cancel();runner.reset();await coordinator.stopNow();say('Stopped.')
      return
    }
    runner.close()
    prompt.value=text
    prompt.focus()
    if(reply.review_before_plan===true){
      say('I may have misheard part of that. Check the words and numbers, then press Enter to review.')
      return
    }
    say('Heard “'+text+'” · edit here or review the plan.')
    await runner.runIntent(text,'speech')
  }
  async function startOrStop(){
    if(coordinator.isKiosk?.()||coordinator.baseUrl==='kiosk://native'){
      if(coordinator.baseUrl==='kiosk://native')document.dispatchEvent(new CustomEvent('hg-kiosk-intent',{detail:prompt.value}))
      return
    }
    if(active?.recorder?.state==='recording'){
      toggle.disabled=true;active.recorder.stop();return
    }
    if(active)return
    runner.close()
    const token=++epoch
    const session=active={}
    toggle.disabled=true
    try{
      const [health,voice]=await Promise.all([coordinator.health(),coordinator.voiceStatus()])
      if(token!==epoch)return
      if(!health.speech_input?.ready)throw Error(health.speech_input?.reason||'Local speech recognition is unavailable.')
      if(voice.mic_off||voice.state==='mic_off')throw Error('Your microphone is off. Enable it under Voice first.')
      if(!navigator.mediaDevices?.getUserMedia||!globalThis.MediaRecorder)throw Error('No microphone capture is available here.')
      session.media=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true},video:false})
      if(token!==epoch){clean(session);return}
      const chunks=[],rec=session.recorder=new MediaRecorder(session.media)
      rec.ondataavailable=e=>{if(e.data?.size&&token===epoch)chunks.push(e.data)}
      rec.onstop=async()=>{
        clean(session)
        if(token!==epoch)return
        try{
          say('Transcribing on this device…')
          await transcribe(new Blob(chunks,{type:rec.mimeType}),token,health.speech_input.generation)
        }catch(e){if(token===epoch)say(e.message)}
        finally{chunks.length=0}
      }
      rec.onerror=()=>{if(token===epoch){cancel();say('Microphone capture stopped. Try typing instead.')}}
      rec.start()
      toggle.disabled=false;toggle.textContent='Finish'
      toggle.setAttribute('aria-label','Finish recording')
      toggle.setAttribute('aria-pressed','true')
      say('Listening · press Finish when ready.')
      timer=setTimeout(()=>{if(token===epoch&&rec.state==='recording')rec.stop()},20000)
    }catch(e){
      clean(session)
      if(token===epoch)say(e.name==='NotAllowedError'?'Microphone permission is off. Type your request below.':e.message)
    }
  }
  window.addEventListener('pagehide',cancel)
  document.addEventListener('visibilitychange',()=>{if(document.hidden)cancel()})
  prompt.addEventListener('input',()=>{if(active)cancel();epoch++})
  coordinator.onProfileChange(()=>{cancel();prompt.value='';say('Ready.')})
  return {cancel,toggle,async fromFile(blob){
    cancel()
    const token=epoch,health=await coordinator.health()
    if(token!==epoch)return
    if(!health.speech_input?.ready)throw Error(health.speech_input?.reason||'Local speech is unavailable.')
    return transcribe(blob,token,health.speech_input.generation)
  }}
}
