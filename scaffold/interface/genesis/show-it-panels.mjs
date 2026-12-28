// Charter: M3, M5 (HANDSFREE_LEVEL = H1, DATA_CLASS_MAX = P0).
// Model Scout, Self-Tuning and the work map. Opening a page only reads. A step of the Scout is asked for with one
// click, shown in the coordinator's own words, and approved with a second click on Yes. Text is always text.
import {el,p,h,row,button} from './controls.mjs'

const OFFLINE='Troll OS is not connected here, so there is nothing real to show.'
const quiet=text=>p(text,'quiet')
const card=(...kids)=>el('div',{className:'hold-frame'},...kids)
const strong=text=>el('strong',{},String(text))
// The Troll OS window only reads. What changes something is said to Trollie, who has his own window.
const sayIt=text=>quiet('On this screen, press Super + Space and type or say “'+text+'”.')
const list=items=>el('ul',{},...items.map(i=>el('li',{},i)))
const failText=e=>String(e?.message||e||'That did not work.')

/** One page: it reads when it opens and drops every answer that comes after it was left, reset or read again. */
function page(api,id,label,read,draw){
  const note=el('div',{id:id+'Note',role:'status','aria-live':'polite'}),body=el('div',{id:id+'Body'})
  const section=el('section',{id,'aria-label':label})
  let turn=0,visit=0
  const live=()=>!!api.coordinator?.isLive?.()
  const self={
    note,live,
    // Alive while this page is open for the same person.
    visit(){const v=visit;return ()=>v===visit},
    async load(...args){
      const mine=++turn,here=self.visit()
      if(!live()){body.replaceChildren(quiet(OFFLINE));return}
      try{
        const data=await read(api.coordinator,...args)
        if(mine===turn&&here())body.replaceChildren(...draw(data,self))
      }catch(e){if(mine===turn&&here())body.replaceChildren(p(failText(e)))}
    },
    clear(){turn++;visit++;note.replaceChildren();body.replaceChildren()}
  }
  return {self,body,
    panel(...top){
      self.clear()
      section.replaceChildren(...top,note,body)
      body.replaceChildren(quiet(live()?'Looking…':OFFLINE))
      self.load()
      return [section]
    },
    reset(){self.clear();body.replaceChildren(quiet('Closed. Open this page again to see it.'))},
    dispose(){self.clear()}}
}

export function createScoutPanel(api){
  const kiosk=()=>!!api.coordinator?.isKiosk?.()
  let timer=0
  const view=page(api,'hgScout','Model Scout',c=>c.showScout(),draw)
  const {self}=view
  const tell=(...kids)=>self.note.replaceChildren(...kids)

  /** Ask for one step. Nothing runs until Yes is clicked on the card that shows the exact plan. */
  async function ask(text,names){
    clearTimeout(timer)
    self.clearAsk?.()
    let current=true
    const here=self.visit(),alive=()=>current&&here()
    self.clearAsk=()=>{current=false}
    tell(quiet('Checking…'))
    try{
      const plan=await api.coordinator.planIntent(text)
      if(!alive())return
      const says=String(plan?.why_line||'Troll OS gave no reason.')
      if(plan?.status!=='planned'||!plan.t2_proposal?.id)return tell(p(says))
      if(names.some(n=>!says.includes(n))){
        tell(p('The list changed, so nothing was started. Look at it again.'))
        return self.load()
      }
      const yes=button('Yes',async e=>{
        if(!e?.isTrusted||yes.disabled||!alive())return
        yes.disabled=no.disabled=true
        try{
          const reply=await api.coordinator.confirmIntent(plan.t2_proposal.id,e.detail===0?'keyboard':'pointer',plan.plan_sha256)
          if(alive())await follow(reply,alive)
        }catch(error){if(alive())tell(p(failText(error)))}
      },'primary')
      const no=button('No',()=>{if(alive()){current=false;tell(quiet('Nothing was done.'))}})
      const words=el('p',{tabIndex:-1},says)
      yes.setAttribute('aria-label','Yes, do this');no.setAttribute('aria-label','No, do nothing')
      tell(el('div',{className:'hold-frame',role:'group','aria-label':'Yes or no'},words,row(yes,no)))
      words.focus?.()
    }catch(e){if(alive())tell(p(failText(e)))}
  }
  async function follow(reply,alive){
    const task=reply?.task
    if(!task?.id)throw Error('Troll OS did not start the step.')
    if(['queued','running'].includes(task.state)){
      const end=button('Stop this step',async()=>{
        end.disabled=true
        try{await api.coordinator.cancelIntent(task.id)}catch(e){if(alive())tell(p(failText(e)))}
      })
      tell(p(task.message||'Working…'),row(end))
      timer=setTimeout(async()=>{
        if(!alive())return
        try{
          const next=await api.coordinator.intentJob(task.id)
          if(alive())await follow(next,alive)
        }catch(e){if(alive())tell(p(failText(e)))}
      },1000)
      return
    }
    if(task.state==='done'&&task.outputs?.length){
      const {bytes}=await api.coordinator.intentOutput(task.id)
      if(!alive())return
      tell(p('Done.'),el('pre',{tabIndex:0,'aria-label':'What happened'},new TextDecoder().decode(bytes)))
    }else tell(p(task.message||task.run?.error||task.state))
    return self.load()
  }
  function step(label,text,names,spoken){
    if(kiosk())return sayIt(text)
    const b=button(label,()=>ask(text,names))
    if(spoken)b.setAttribute('aria-label',spoken)
    return b
  }
  function draw(d){
    const out=[],online=d.can_look!==false   // what cannot be done right now is not offered
    if(d.problem)out.push(p(d.problem))
    if(online)out.push(row(step('Look for new models','look for new models',[])))
    if(d.trial){
      out.push(h('Last test'),card(strong(d.trial.repo),quiet('For: '+d.trial.title),
        p((d.trial.passed?'Passed. ':'Did not pass. ')+d.trial.why),
        ...(d.can_keep?[step('Keep it','keep it',[d.trial.repo],'Keep '+d.trial.repo)]:[])))
    }
    out.push(h('Kept'))
    if(d.in_use?.length)out.push(...d.in_use.map(m=>card(strong(m.repo),quiet('For: '+m.title+' · '+m.size+' · '+m.licence),p(m.use),
      ...(m.repo===d.can_remove?[step('Remove it','remove that model',[m.repo],'Remove '+m.repo)]:[]))))
    else out.push(quiet('No model from the Scout is kept.'))
    out.push(h('Suggestions'))
    if(d.at)out.push(quiet('From the search on '+String(d.at).slice(0,10)+'. Finding a model does not mean it works.'))
    if(d.note)out.push(p('The search is not complete: '+d.note))
    for(const c of d.candidates||[]){
      const about=['Size: '+c.size+'. Licence: '+c.licence+'.','Version: '+c.revision+'.',
        c.claims?'The makers claim: '+c.claims+'.':'The makers list no test results.']
      if(c.based_on)about.push('Made from: '+c.based_on+'. Its own licence was not checked.')
      out.push(card(strong(c.number+'. '+c.repo),quiet('For: '+c.need),p('Why: it would add '+c.adds+'.'),...about.map(quiet),
        c.obstacle?p(c.obstacle):!online?quiet('Downloading is not possible right now.'):step('Download and test','try number '+c.number,[c.repo,c.revision],'Download and test '+c.repo)))
    }
    if(!d.candidates?.length)out.push(quiet(d.at?'The last search found nothing good enough.':'I have not looked yet.'))
    out.push(h('What I am looking for'))
    if(d.needs?.length)out.push(list(d.needs.map(n=>n.title+(n.found===null?'':n.found?': '+n.found+' found':
      ': nothing good enough'+(n.why?'. Most common reason: '+n.why:'')))))
    else out.push(quiet('Nothing. No ability is waiting for a model.'))
    return out
  }
  return {
    panel(){
      clearTimeout(timer);self.clearAsk?.()
      return view.panel(
        p('I look for models that could fill a gap in Troll OS. Every step asks you first. Downloading and testing are one step.'),
        p('Keeping a model saves the choice. Under Kept, each model says if its ability is connected to it.'))
    },
    reset(){clearTimeout(timer);self.clearAsk?.();view.reset()},
    dispose(){clearTimeout(timer);self.clearAsk?.();view.dispose()}
  }
}

const STATE={live:'On',waiting:'Waiting for data',off:'Off'}
const measured=m=>m?Object.entries(m).map(([k,v])=>k+': '+v).join(', '):''
export function createSelfTunePanel(api){
  const view=page(api,'hgSelfTune','Self-Tuning',c=>c.selfTuneStatus(),draw)
  const {self}=view
  function record(r){
    const when=new Date(r.at*1000).toLocaleString()
    const numbers=[r.before&&'Before: '+measured(r.before)+'.',r.after&&'After: '+measured(r.after)+'.'].filter(Boolean)
    return card(strong(r.setting),p(r.changed+'. '+r.why),...numbers.map(quiet),quiet(when+' · '+r.outcome))
  }
  function draw(d){
    const undo=button('Undo',async()=>{
      const here=self.visit()
      undo.disabled=true
      try{
        const r=await api.coordinator.selfTuneUndo(d.undo.entry)
        if(!here())return
        self.note.replaceChildren(p(r.message+(r.saved===false?' It is not saved yet. I will keep trying.':'')))
      }catch(e){if(here())self.note.replaceChildren(p(failText(e)))}
      if(here())await self.load()
    },'primary')
    undo.id='hgSelfTuneUndo'
    undo.disabled=!d.undo
    if(d.undo)undo.setAttribute('aria-label','Undo. '+d.undo.says)
    const records=[...(d.records||[])].reverse(),kept=records.filter(r=>r.outcome!=='put back'),tried=records.filter(r=>r.outcome==='put back')
    return [
      p(d.message),row(...(api.coordinator?.isKiosk?.()?[]:[undo]),quiet(d.undo?d.undo.says:'There is nothing to undo.')),
      ...(d.undo&&api.coordinator?.isKiosk?.()?[sayIt('roll back the last tuning')]:[]),
      h('What I may tune'),...d.settings.map(s=>card(strong(s.title+' · '+(STATE[s.state]||s.state)),
        ...(s.on?[p('Now: '+s.now+(s.testing?' (this is a test)':'')),...[s.lacks,s.waiting_for].filter(Boolean).map(quiet)]:[quiet(s.why_off)]))),
      h('What I noticed'),...(d.proposals?.length?d.proposals.map(x=>card(p(x.proposal))):[quiet('No tool keeps failing in what I recorded.')]),
      quiet(d.learned_router),
      h('What I kept or rolled back'),...(kept.length?kept.map(record):[quiet('Nothing yet.')]),
      h('What I tried and put back'),...(tried.length?tried.map(record):[quiet('Nothing yet.')])]
  }
  return {...view,panel:()=>view.panel(p('I test small changes to my own settings, one at a time, and keep only what is measurably better.'))}
}

export function createWorkMapPanel(api){
  const view=page(api,'hgWorkMap','Work map',(c,project,changed)=>c.showWorkMap(project,changed),draw)
  const {self}=view
  const names=jobs=>list(jobs.map(j=>j.title))
  function draw(d){
    if(!d.projects.length)return [quiet('There is no project yet. Make one in Planning and its jobs appear here.'),
      row(button('Open Planning',()=>api.navigate('planning')))]
    const pick=d.projects.map(x=>{
      const b=button(x.name,()=>self.load(x.id))
      b.setAttribute('aria-pressed',String(x.id===d.project))
      return b
    })
    const out=[el('div',{className:'row',role:'group','aria-label':'Projects'},...pick)]
    if(d.circle)return [...out,p(d.circle)]
    if(!d.order.length)return [...out,quiet(d.done?'Every job in this project is done.':'This project has no jobs yet.')]
    if(d.changed){
      const box=el('div',{className:'hold-frame',role:'status'},strong('If “'+d.changed.title+'” changes'),
        d.affected.length?list(d.affected.map(a=>a.title+' (because of '+a.because_of+')')):p('No other job is affected.'))
      out.push(box)
    }
    out.push(h('Next'),d.next.length?names(d.next):quiet('Nothing can start now.'))
    if(d.doing.length)out.push(h('Being done'),names(d.doing))
    out.push(h('Blocked'),d.blocked.length?list(d.blocked.map(j=>j.title+': '+[j.by_you&&'you marked it blocked',
      j.waits_for.length&&'waits for '+j.waits_for.join(', ')].filter(Boolean).join('; '))):quiet('Nothing is blocked.'))
    out.push(h('Order'),el('ol',{},...d.order.map(b=>el('li',{},b.map(j=>j.title).join(' + ')))),
      quiet('Jobs on one line could be done side by side.'+(d.hidden?' '+d.hidden+' extra links are hidden because the others already say the same.':'')))
    out.push(d.path?p('Longest chain: '+d.path.join(' → ')):quiet(d.path_note))
    out.push(h('What would a change affect?'),el('div',{className:'row'},...d.order.flat().map(j=>{
      const b=button(j.title,()=>self.load(d.project,j.id))
      b.setAttribute('aria-label','What would a change to '+j.title+' affect?')
      b.setAttribute('aria-pressed',String(d.changed?.id===j.id))
      return b
    })))
    return out
  }
  return {...view,panel:()=>view.panel(p('This shows the jobs of your projects in Planning. It changes nothing.'))}
}
