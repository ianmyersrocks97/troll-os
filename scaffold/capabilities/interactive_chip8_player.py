"""Standalone offline cabinet for the single first-party HIVE-367 cartridge."""
HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

PLAYER = r"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; base-uri 'none'; form-action 'none'">
<title>Lumen Relay · HIVE</title>
<style>
*{box-sizing:border-box}html{color-scheme:dark}body{margin:0;min-height:100svh;display:grid;place-items:center;background:#11191b;color:#f8f1d7;font:16px system-ui,sans-serif}
main{width:min(44rem,100%);padding:clamp(16px,4vw,38px)}header,footer,.line,.tools{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header,footer,.line{font:600 .76rem ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;color:#abc0b7}
header{border-bottom:1px solid #36443f;padding-bottom:14px}.tag{display:flex;align-items:center;gap:9px}.mark{width:16px;height:16px;background:#ffba55;clip-path:polygon(25% 0,75% 0,75% 25%,100% 25%,100% 75%,75% 75%,75% 100%,25% 100%,25% 75%,0 75%,0 25%,25% 25%)}
h1{font-size:clamp(2.25rem,8vw,4.5rem);font-weight:800;letter-spacing:-.07em;line-height:1;margin:.37em 0 .16em}
p{line-height:1.45;color:#c8d5cd;margin:.5rem 0 1.2rem}.glass{padding:12px;border:1px solid #435148;border-radius:18px;background:#17221f;box-shadow:inset 0 0 0 6px #1d2d29}
canvas{display:block;width:100%;image-rendering:pixelated;background:#061615;border-radius:7px}
.line{margin:16px 0 12px}#status{color:#ffca71}#moves{font-variant-numeric:tabular-nums}.deck{display:grid;grid-template-columns:1fr auto;align-items:center;gap:1rem}
.pad{display:grid;grid-template-columns:repeat(3,minmax(44px,64px));gap:5px;align-items:center}.pad button{font-size:1.5rem;font-weight:700;padding:0}
.pad button:first-child{grid-column:2}.pad button:nth-child(2){grid-column:1}
button,.load{display:inline-grid;place-items:center;border:1px solid #51625d;color:inherit;background:#24322f;border-radius:10px;cursor:pointer;font:600 .97rem system-ui;min-height:46px;padding:9px 15px;touch-action:manipulation}
button:hover,.load:hover{border-color:#d7d8ac}button:active,button.active{background:#ffca71;color:#11191b}
button:focus-visible,.load:focus-within{outline:3px solid #ffca71;outline-offset:3px}
button:disabled{opacity:.5;cursor:default}.tools{flex-wrap:wrap;justify-content:end;max-width:240px}
#save{background:#ffca71;color:#11191b;border-color:#ffca71}
.load{position:relative;overflow:hidden}.load input{opacity:0;cursor:pointer;position:absolute;inset:0;width:100%}
#hint{margin:1rem 0;font-size:.9rem;min-height:1.35em}footer{border-top:1px solid #36443f;padding-top:14px;font-size:.71rem}
@media(max-width:490px){.deck{grid-template-columns:auto;justify-items:center}.tools{max-width:100%;justify-content:center;gap:6px}.tools>*{font-size:.9rem;padding:8px 12px}.pad{grid-template-columns:repeat(3,62px)}}
</style></head><body>
<main>
<header><span class="tag"><span class="mark"></span>HIVE Arcade</span><span>Cartridge 01 / CHIP-8</span></header>
<h1>Lumen Relay</h1><p>Pilot the spark from the bottom left to the beacon in the top right. Slip through the breaks in the two walls.</p>
<div class="glass"><canvas id="screen" width="64" height="32" role="img" aria-label="Lumen Relay game board"></canvas></div>
<div class="line"><output id="status" aria-live="polite"></output><span id="moves"></span></div>
<div class="deck">
<div class="pad" aria-label="Move spark">
<button data-key="2" aria-label="Up">↑</button><button data-key="4" aria-label="Left">←</button>
<button data-key="8" aria-label="Down">↓</button><button data-key="6" aria-label="Right">→</button>
</div>
<div class="tools"><button id="save">Save</button><label class="load">Load<input type="file" id="load" accept=".json,application/json" aria-label="Load a Lumen Relay save"></label><button id="restart">Restart</button></div>
</div>
<p id="hint" role="status">Tap a direction or use the arrow keys, WASD, or keys 2, 4, 6 and 8.</p>
<footer><span>64 × 32 / 4 KiB</span><span>Offline • 256 taps per run</span></footer>
</main>
<script>
"use strict";
const rom=Uint8Array.from("__ROM__".match(/../g),x=>parseInt(x,16));
const hex=bytes=>Array.from(bytes,n=>n.toString(16).padStart(2,"0")).join("");
function boot(){
  const ram=new Uint8Array(4096),v=new Uint8Array(16),pixels=new Uint8Array(256);
  ram.set(rom,512);
  let pc=512,index=0,ticks=0,keys="";
  function cycle(key){
    for(let budget=64;budget>0;budget--){
      if(pc<512 || pc>=__CODE_END__ || pc%2) throw Error("Cartridge code boundary");
      const op=ram[pc]*256+ram[pc+1],x=(op>>8)&15,y=(op>>4)&15,k=op&255;
      if((op&0xf0ff)===0xf00a && key===null) return;
      pc+=2; ticks++;
      switch(op>>12){
        case 0: if(op!==0xe0) throw Error("System instruction"); pixels.fill(0); break;
        case 1: pc=op&4095;break;
        case 3: if(v[x]===k)pc+=2;break;
        case 4: if(v[x]!==k)pc+=2;break;
        case 6: v[x]=k;break;
        case 7: v[x]+=k;break;
        case 8: if(op&15)throw Error("Register instruction");v[x]=v[y];break;
        case 10:index=op&4095;break;
        case 13:{
          const left=v[x],top=v[y];v[15]=0;
          for(let r=0;r<(op&15) && top+r<32;r++){
            for(let c=0;c<8 && left+c<64;c++){
              if(!(ram[index+r] & (128>>c)))continue;
              const bit=(top+r)*64+left+c,offset=bit>>3,mask=128>>(bit&7);
              if(pixels[offset]&mask)v[15]=1;
              pixels[offset]^=mask;
            }
          } break;
        }
        case 15:if(k!==10)throw Error("Input instruction");v[x]=key;key=null;break;
        default:throw Error("Unsupported instruction");
      }
    }
    throw Error("Cartridge time limit");
  }
  cycle(null);
  return {v,pixels,get keys(){return keys;},
    tap(n){
      if(!/^[2468]$/.test(n) || v[7] || keys.length>=256)throw Error("Invalid move");
      cycle(Number(n));keys+=n;
    },
    save(){return JSON.stringify({version:1,game:"lumen-relay",config:"chip-8",rom_sha256:"__HASH__",
      keys,pc,i:index,registers:hex(v),display:hex(pixels),instructions:ticks});}
  };
}
function replay(keys){
  if(typeof keys!=="string" || !/^[2468]{0,256}$/.test(keys))throw Error("Invalid replay");
  const instance=boot();
  for(const key of keys)instance.tap(key);
  return instance;
}
const $=id=>document.getElementById(id), screen=$("screen"), ctx=screen.getContext("2d");
const buttons=Array.from(document.querySelectorAll("[data-key]")),help=$("hint").textContent;
const keyMap={arrowup:"2",w:"2",2:"2",arrowleft:"4",a:"4",4:"4",arrowright:"6",d:"6",6:"6",arrowdown:"8",s:"8",8:"8"};
let game=replay("__START__"), held=null, serial=0;
function ended(){return game.v[7]===1 || game.keys.length>=256;}
function paint(){
  ctx.fillStyle="#061615";ctx.fillRect(0,0,64,32);ctx.fillStyle="#ffcf75";
  for(let bit=0;bit<2048;bit++)if(game.pixels[bit>>3]&(128>>(bit&7)))ctx.fillRect(bit%64,bit>>6,1,1);
  const status=game.v[7]?"Beacon lit":ended()?"Tap limit":("Column "+(game.v[0]/8+1)+" / Row "+(game.v[1]/8+1));
  screen.setAttribute("aria-label",status);
  $("status").textContent=status;$("moves").textContent=game.keys.length+" taps";
  for(const b of buttons)b.disabled=ended();
  $("hint").textContent=game.v[7]?"Relay complete. Try to reach the beacon in 16 taps.":ended()?"Restart to play a new round.":help;
}
function release(){held=null;for(const b of buttons)b.classList.remove("active");}
function move(n){if(!ended()){serial++;game.tap(n);paint();}}
for(const button of buttons)button.onclick=()=>{release();move(button.dataset.key);};
window.addEventListener("keydown",e=>{
  const key=e.key.toLowerCase();
  if(!Object.hasOwn(keyMap,key) || e.altKey || e.ctrlKey || e.metaKey)return;
  e.preventDefault();
  if(held!==null || e.repeat || ended())return;
  held=key;buttons.find(b=>b.dataset.key===keyMap[key]).classList.add("active");
});
window.addEventListener("keyup",e=>{
  if(e.key.toLowerCase()!==held)return;
  const key=keyMap[held];release();move(key);
});
window.addEventListener("blur",release);
$("restart").onclick=()=>{serial++;release();game=boot();paint();};
$("save").onclick=()=>{
  const a=document.createElement("a"),url=URL.createObjectURL(new Blob([game.save()],{type:"application/json"}));
  a.download="lumen-save.json";a.href=url;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$("load").onchange=async e=>{
  const file=e.target.files[0];e.target.value="";if(!file)return;
  const token=++serial;release();
  try{
    if(file.size<1 || file.size>4096 || !/\.json$/i.test(file.name))throw Error("File limit");
    const raw=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
    if(token!==serial)return;
    const next=replay(JSON.parse(raw).keys);
    if(raw!==next.save())throw Error("Save mismatch");
    release();game=next;paint();$("hint").textContent="Save verified. Continue from here.";
  }catch{if(token===serial)$("hint").textContent="That save failed verification. Your current game is unchanged.";}
};
paint();
</script></body></html>"""
