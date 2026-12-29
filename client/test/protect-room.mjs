// Production smoke checks can read the normal room and relay transient test
// impacts. Never let a clean test profile create or replace a player's save.
export async function protectRoom(page,url) {
  if(url.protocol==='file:')return
  await page.addInitScript(()=>{
    const send=WebSocket.prototype.send
    WebSocket.prototype.send=function(message){
      if(typeof message==='string'){
        try { if(JSON.parse(message)?.type==='world_save')return } catch { /* another transport */ }
      }
      return send.call(this,message)
    }
  })
}
