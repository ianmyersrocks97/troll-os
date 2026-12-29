// HAUNT's local /gore namespace (Case File v48+). Practice only: no player seat,
// scene data, stored credentials, backlog, or forwarding from one relay to another.
export function practiceRelay(hive,changed) {
  let socket=null, epoch=null, receive=null, label=''
  const status=text=>{label=text;changed()}
  function close() {
    const old=socket
    socket=epoch=null
    old?.close()
    status('')
  }
  function pair(code) {
    if (!receive) return
    if (socket) return close()
    if (code.length<12 || code.length>128) return status('Check pairing code')
    const ws=socket=new WebSocket('ws://127.0.0.1:3100/socket.io/?EIO=4&transport=websocket')
    status('Connecting')
    ws.onmessage=({data})=>{
      if (socket!==ws || typeof data!=='string' || data.length>2048) return
      if (data==='2') return ws.send('3')
      if (data.startsWith('0')) {
        ws.send('40/gore,'+JSON.stringify({code}))
        code=''
        return
      }
      if (data.startsWith('44/gore,')) {close();status('Pairing refused');return}
      if (!data.startsWith('42/gore,')) return
      let frame
      try {frame=JSON.parse(data.slice(8))} catch {return}
      if (!Array.isArray(frame) || frame.length!==2) return
      const [name,packet]=frame
      if (name==='gore_window') {
        epoch=typeof packet==='string' && /^[a-f0-9]{24}$/.test(packet) ? packet : null
        status(epoch ? 'HAUNT linked' : 'Waiting for round')
      } else if (name==='gore_trigger' && epoch && packet?.window===epoch && packet.trigger?.source==='haunt_ar') {
        receive?.(packet.trigger) // the shared physics receiver validates the six fields
      }
    }
    ws.onclose=()=>{if(socket===ws){socket=epoch=null;status('HAUNT disconnected')}}
  }
  return {
    pair,close,
    get paired(){return !!socket},
    get label(){return label},
    subscribe(fn) {
      receive=fn
      const off=hive?.subscribe?.(event=>{if(!socket)fn(event)})
      return ()=>{receive=null;off?.();close()}
    },
    send(event) {
      if (!socket) return hive?.send(JSON.stringify(event))
      if (!epoch || socket.readyState!==1 || socket.bufferedAmount>4096) return
      const length=Math.hypot(...event.normal)
      if (!(length>0)) return
      const trigger={...event,normal:event.normal.map(x=>x/length)}
      socket.send('42/gore,'+JSON.stringify(['gore_trigger',{window:epoch,trigger}]))
    }
  }
}
