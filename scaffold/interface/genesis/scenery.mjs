import {h01} from 'city/renderer/grid.ts'

// A low-frequency glyph layer, independent of the live figure.
export function scene(cols,rows,mood,time,put){
  const mid=cols>>1
  const floor=rows-2
  const text=(x,y,s,c)=>{for(let i=0;i<s.length;i++)put(x+i,y,s[i],c)}
  for(let i=0;i<cols*rows/36;i++){
    const x=Math.floor(h01(i,4,7)*cols),y=Math.floor(h01(i,7,12)*rows)
    const b=h01(i,5,14)
    const star=mood==='space'&&b>.66
    put(x,y,star?(b>.96?'*':'+'):b>.94?'+':'.',star?3:1)
  }
  if(mood==='city'){
    for(let x=1;x<cols;x+=2){
      const k=h01(x,0,1)
      const h=Math.floor(rows*(.11+.55*k))
      for(let y=0;y<h;y++){
        const i=(y+Math.floor(3*time)+13*x)%h
        if(i<h*.33)continue
        put(x,y,k>.52?'1':'0',i===h-1?4:2)
      }
    }
    for(let x=0;x<cols;){
      const w=3+Math.floor(h01(x,3,1)*9)
      const h=Math.round(rows*(.12+.5*h01(x,4,2))*(.18+Math.abs(x-mid)/mid))
      const y=floor-h
      for(let j=y;j<floor;j++){
        for(let i=0;i<w;i++){
          const edge=!i||i===w-1
          put(x+i,j,j===y?'+-'.charAt(+!edge):edge?'|':h01(i,j,x)>.65?':':' ',edge?4:2)
        }
      }
      if(w>6){put(x+(w>>1),y-1,'|',5);put(x+(w>>1),y-2,'+',6)}
      x+=w+1
    }
    text(0,floor,'='.repeat(cols),4)
  }else if(mood==='neighborhood'){
    for(let x=0;x<cols;x++){
      const h=Math.floor(2+rows*(.03+.025*Math.sin(x*.1)))
      for(let dy=1;dy<h;dy++)put(x,rows-dy,dy===h-1?'~':'.',dy===h-1?4:1)
    }
    for(let x=2;x<cols-6;x+=14){
      const left=h01(x,9,7)<.5
      const model=left?['    .+ .','   *###*','  *#amm#*','   *#*#*','     |','    /|\\']:['     /\\','    /  \\___','   /____\\__\\','   | [] |..|','   |_:__|__|']
      model.forEach((s,i)=>text(x,floor-model.length-1+i,s,3+i%3))
    }
  }else if(mood==='space'){
    const x=Math.floor(cols*.82),y=Math.floor(rows*.26)
    for(let i=-12;i<=12;i++)for(let j=-6;j<=6;j++){
      const r=Math.hypot(i,j*1.5)
      if(r<5)put(x+i,y+j,i+j<0?'#':'.',3)
      else if(Math.abs(j+.19*i)<.55)put(x+i,y+j,'-',4)
    }
  }else if(mood==='greek'){
    for(const x of [1,cols-9]){
      for(let j=0;j<3;j++){
        text(x,1+j,['========','@=----=@',' +----+ '][j],5)
        text(x,floor-2+j,[' +----+ ','@=----=@','========'][j],5)
      }
      for(let j=4;j<floor-2;j++)text(x,j,' ||::|| ',3)
    }
    for(let j=0;j<12;j++){
      const x=mid+Math.round(cols*(.22+.12*Math.sin(j*.14)))
      const y=floor-1-Math.round(j*j*rows/580)
      text(x,y,'<//',4);text(cols-x-3,y,'\\\\>',4)
    }
  }
}
