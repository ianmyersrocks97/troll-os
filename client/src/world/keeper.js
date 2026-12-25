// Keeps the room: in this browser at once, in boxworld_state.json through the service. One save at a time, and never over
// something newer: two rooms that went different ways are a question for him, not a guess.
import {createRoom} from './room.js'

/** The same room, whoever saved it last and wherever he stood. */
const bare = s => JSON.stringify({...s, rev: 0, player: null})

/** link: load() and save(). local: get() and set() of {dirty, state}. ask({theirs, mine}) shows the question and returns what takes it away.
 *  adopt(state) puts another room in place of this one. */
export function createKeeper({room, file, link, local, ask, adopt, wait = 1200, again = 5000}) {
  let dirty = false, edits = 0, busy = false, more = false, timer = 0, question = null, apart = false, note = 'Not saved yet.'
  const plan = ms => { clearTimeout(timer); timer = setTimeout(save, ms) }
  // All windows share the browser's copy, so an old one leaves a newer one alone.
  const keep = changed => { const state = file(); return (local.get()?.state?.rev ?? 0) <= state.rev && local.set({dirty: changed, state}) }
  const settle = () => { question?.(); question = null }
  function touched() { dirty = true; edits++; plan(wait) }
  function take(state) { settle(); adopt(state); dirty = more = false; clearTimeout(timer); local.set({dirty, state: room.state()}) }
  async function save() {
    clearTimeout(timer)
    if (question) return
    if (busy) { more = true; return }
    busy = true; more = false
    const state = file(), at = edits, kept = keep(true), r = await link.save(state)
    busy = false
    if (r.ok) {
      room.rev = r.rev; dirty = edits !== at
      local.set({dirty, state: dirty ? file() : {...state, rev: r.rev}})
      note = 'Saved in boxworld_state.json, ' + new Date().toLocaleTimeString()
      if (dirty || more) plan(wait)
    } else if (r.error === 'conflict') clash()
    else {
      note = !kept ? 'This browser could not keep the room. Save it to a file.' : link.open ? 'Kept in this browser. The file could not be written; it is tried again.' : 'Kept in this browser. The telemetry service writes boxworld_state.json when it runs.'
      if (link.open) plan(again)
    }
  }
  function clash() {
    if (question) return
    note = 'Not saved: two versions of your base wait for your choice.'
    const choice = f => async () => { const r = await link.load(); if (r.ok && question) f(r.state); return r.ok }
    question = ask({
      theirs: choice(state => { if (state) take(state); else { settle(); touched() } }),
      mine: choice(state => { settle(); room.rev = state?.rev ?? 0; touched(); save() }),
    })
  }
  return {
    save, touched, get note() { return note }, get dirty() { return dirty },
    /** At the start. {state, broken}: the room to show, and the name of a damaged file that was put aside. */
    async open() {
      let mine = local.get()
      if (!mine?.state || createRoom(mine.state).damaged) mine = null
      const r = await link.load()
      if (!r.ok) { dirty = !!mine?.dirty; return {state: mine?.state ?? null} }
      if (!r.state) { dirty = !!mine; return {state: mine?.state ?? null, broken: r.broken} }
      if (mine?.dirty) {
        const same = bare(mine.state) === bare(r.state)          // it was saved, only the answer never came
        apart = !same && mine.state.rev !== r.state.rev
        if (!same) { dirty = true; return {state: mine.state} }
      }
      const state = mine?.state.player && mine.state.rev <= r.state.rev && bare(mine.state) === bare(r.state) ? {...r.state, player: mine.state.player} : r.state
      local.set({dirty: false, state})
      return {state}
    },
    /** Once the page can ask. */
    begin() { if (apart) clash(); else if (dirty) save(); apart = false },
    /** The service came back while the page was open. */
    async reconcile() {
      if (question) return
      const r = busy ? null : await link.load()
      if (!r || busy) { more = true; return }
      if (!r.ok || question) return
      if (r.state && r.state.rev !== room.rev) {
        if (!dirty) return take(r.state)
        if (bare(r.state) !== bare(file())) return clash()
        room.rev = r.state.rev
      }
      if (dirty || !r.state && room.rev) save()
    },
    /** A room from a file of his takes the place of this one. */
    replace(state) { const rev = room.rev; take({...state, rev}); touched(); save() },
    /** The page is going away. Where he stands is kept too, but never over unsaved work of another window. */
    leave() { if (!question && (dirty || !local.get()?.dirty)) keep(dirty) },
  }
}
