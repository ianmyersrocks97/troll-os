// A small field scene for testing the same plugins as Box World. Everything
// decorative is batched by geometry, semantic surface and shadow state.
export function createVillage(T, scene, lean) {
  let seed = 471
  const rand = () => (seed = (Math.imul(seed,1664525)+1013904223)>>>0)/4294967296
  const choose = a=>a[Math.floor(rand()*a.length)]
  const {PI,sin,cos} = Math, tau=PI*2
  const box = new T.BoxGeometry(), globe = new T.IcosahedronGeometry(.5,0), bush = new T.IcosahedronGeometry(.5,1)
  const cone = new T.ConeGeometry(.5,1,8), pole = new T.CylinderGeometry(.5,.5,1,10), sharp = new T.ConeGeometry(.5,1,5)
  const batches = new Map(), things = new T.Group(), pose = new T.Object3D()
  const collider = [], emissive = [], lights = []
  const wood = ['#764239','#603a35','#714134','#8a5340'], tiles = ['#aa4335','#b95338','#c75c3f','#9c3930','#ca6d4d']
  const paving = ['#948375','#b8a18a','#ab9788','#a79281','#b6a18e','#968677']
  const groundColors = ['#6a8f54','#83a65b','#82a05d','#9da84d','#567a50']
  const hover = new T.Group()
  scene.add(things,hover)
  const materials = new Map(), tempColor = new T.Color()
  function material(id,lit) {
    const key=id+':'+lit
    if(!materials.has(key)) {
      const m = new T.MeshStandardMaterial({color:0xffffff,roughness: .91, flatShading:true})
      m.name = 'Field surface '+id
      m.userData.semanticId = id
      if (lit) {m.emissive.set('#ffc060');m.emissiveIntensity=.47;emissive.push(m)}
      materials.set(key,m)
    }
    return materials.get(key)
  }
  // Local origin and rotation for a building.
  let ox=0,oz=0,rot=0
  function at(x,z,angle=0) {ox=x;oz=z;rot=angle}
  function part(shape,id,color,x,y,z,w,h,d,roll=0,tilt=0,turn=0,solid=false,glow=false) {
    const X=ox+x*cos(rot)+z*sin(rot), Z=oz-x*sin(rot)+z*cos(rot)
    pose.position.set(X,y,Z)
    pose.rotation.set(tilt,turn+rot,roll,'YXZ')
    pose.scale.set(w,h,d)
    pose.updateMatrix()
    const key = [shape.id,id,+solid,+glow].join(':')
    if(!batches.has(key)) batches.set(key,{shape,id,solid,glow,items:[]})
    batches.get(key).items.push([pose.matrix.clone(),color])
    if(solid && y+h*.5>0.26 && y-h*.5<1.72) {
      collider.push({x:X,z:Z,angle:rot+turn,w:w*.5,d:d*.5})
    }
  }
  function block(id,color,x,y,z,w,h,d,roll=0,tilt=0,turn=0,solid=false,glow=false) {
    part(box,id,color,x,y,z,w,h,d,roll,tilt,turn,solid,glow)
  }
  function beam(x1,y1,x2,y2,z,wide=.14,depth=.13,color='#573332') {
    block(12,color,(x1+x2)*.5,(y1+y2)*.5,z,Math.hypot(y2-y1,x2-x1),wide,depth,Math.atan2(y2-y1,x2-x1))
  }
  function tree(x,y,z,size,evergreen) {
    part(pole,65,'#533737',x,y+size*.34,z,size*.095,size*.72,size*.095)
    if(evergreen) {
      for(let i=0;i<4;i++){
        const r=size*(.52-i*.078)
        part(sharp,64,['#234e45','#326756','#498059','#659459'][i],x,y+size*(.46+i*.16),z,r,size*.49,r,0,0,i*.712)
      }
    } else {
      const tones = choose([['#6d8b39','#9bab3b','#c7ba45'],['#975439','#cf6f2e','#ef9c3c'],['#527a44','#80a744','#a4b948']])
      part(bush,63,tones[0],x,y+size*.61,z,size*.72,size*.56,size*.65)
      for(let i=0;i<7;i++) {
        const t=i*tau/7, scale=size*(.39+rand()*.24)
        part(bush,63,tones[1+(i%2)],x+cos(t)*size*.224,y+size*(.64+rand()*.18),z+sin(t)*size*.204,scale,scale*(.87+rand()*.18),scale,rand(),0,t)
      }
      part(bush,63,tones[2],x,y+size*.92,z,size*.5,size*.36,size*.46,.2)
    }
  }
  function windowAt(x,y,z,w,h,lit=true) {
    block(12,'#382d32',x,y,z,w+.21,h+.22,.108)
    block(17,lit?'#f7b749':'#60808d',x,y,z+.067,w,h,.073,0,0,0,false,lit)
    for(const k of [-.5,0,.5]) block(12,'#604034',x+w*k,y,z+.12,.06,h+.08,.08)
    block(12,'#482c26',x,y+.02,z+.133,w,.074,.08)
    block(13,'#87553a',x,y-h*.5-.14,z+.08,w+.37,.13,.27)
    if(lit) {
      for(let i=0;i<6;i++) part(globe,63,choose(groundColors),x+(rand()-.5)*w,y-h*.5-.08,z+.22,.25,.16,.21)
      for(let i=0;i<4;i++) part(globe,72,choose(['#ca4650','#ef9485','#fbdb99']),x+(rand()-.5)*w,y-h*.5+.02,z+.23,.12,.10,.1)
    }
  }
  function lamp(x,y,z) {
    block(12,'#543331',x,y+.35,z-.18,.085,.095,.6)
    part(cone,125,'#2d363f',x,y+.234,z,.44,.28,.44)
    block(17,'#ffbb4d',x,y-.035,z,.267,.36,.267,0,0,0,false,true)
    for(const k of [-1,1]) block(125,'#322e2c',x+k*.142,y,z+.14,.035,.385,.033)
    block(125,'#283341',x,y-.24,z,.36,.08,.36)
  }
  function house(x,z,angle,w,d,h,rich=true) {
    at(x,z,angle)
    const hw=w*.5, face=d*.5, peak=h+w*.435
    const paint=choose(['#e5c299','#f5d0a3','#e8b68a','#ebcfab'])
    block(11,paint,0,h*.5,0,w,h,d,0,0,0,true)
    block(9,'#998175',0,.27,0,w+.22,.55,d+.2)
    for(let sign of [-1,1]) {
      const g=sign*(face+.036)
      for(let b=0;b<6;b++) {
        const dy=(peak-h)/6
        block(11,paint,0,h+dy*(b+.4),g*.92,w*(1-(b+.25)/6),dy*1.03,d*.10)
      }
      for(const r of [-1,1]){
        block(12,choose(wood),r*(hw-.06),h*.5,g,.19,h+.1,.18)
        beam(r*(hw-.08),h-.98,r*(hw-.91),h-.12,g,.14,.17)
        beam(r*(hw+.31),h-.16,0,peak+.11,g+.15*sign,.19,.21)
      }
      block(12,'#593334',0,h,g,w+.18,.19,.24)
      block(12,'#704338',0,(peak+h)*.5,g,.17,peak-h,.21)
      block(12,'#724533',0,2.5,g,w,.16,.18)
    }
    for(let r of [-1,1]){
      for(let b=0;b<4;b++) block(12,choose(wood),r*hw,h*.5,(b/3-.5)*d,.15,h,.17)
      block(12,choose(wood),r*hw,h-.1,0,.26,.22,d+.29)
      block(12,choose(wood),r*hw,2.49,0,.2,.16,d+.15)
      const yRise=peak-h+.4, run=hw+.46, slope=Math.atan2(yRise,run), length=Math.hypot(run,yRise)
      block(12,'#563739',r*run*.5,h-.26+yRise*.5,0,length+.08,.217,d+1.11,-r*slope)
      const rows=rich?9:5
      for(let j=0;j<rows;j++) {
        const t=(j+.5)/rows, strips=rich?Math.ceil(d*1.4):3
        for(let k=0;k<strips;k++) block(1,choose(tiles),r*run*t,peak+.37-t*yRise,(k+.5-strips*.5)*(d+1.08)/strips,
          length/rows+.058,.14,(d+1.08)/strips-.008,-r*slope)
      }
      block(12,'#62382e',r*run,h-.19,0,.23,.21,d+1.2)
      if(rich) for(const u of [-.52,.52]) {
        const cx=hw*r*.55
        beam(cx,h+.1,cx*.21,peak-.43,face+.094,.115,.15)
        block(12,choose(wood),u*hw,1.38,face+.08,.15,2.28,.18)
      }
    }
    block(1,'#85352f',0,peak+.32,0,.28,.25,d+1.33)
    block(6,'#964833',-hw*.58,peak-.36,-.52,.65,2.8,.72)
    block(6,'#713936',-hw*.58,peak+1.03,-.52,.85,.18,.93)
    block(9,'#dcb797',-hw*.58,peak+1.16,-.52,.81,.10,.89)
    block(12,'#472f32',0,1.15,face+.11,1.42,2.28,.17)
    for(let i=0;i<6;i++) block(13,choose(wood),(i-2.5)*.18,1.06,face+.21,.17,2.12,.07)
    block(125,'#373033',0,.57,face+.253,1.12,.09,.07)
    block(125,'#373033',0,1.58,face+.253,1.12,.09,.07)
    part(globe,129,'#eba94b',.35,1.11,face+.32,.14,.14,.16)
    for(const r of [-1,1]) {
      windowAt(r*hw*.704,1.52,face+.085,w*.153,1.13)
      if(h>3.45) windowAt(r*hw*.48,h-.86,face+.06,w*.172,1.01,rich)
    }
    if(h>3.45) windowAt(0,peak-.86,face+.06,.64,.84)
    if(rich) {
      for(let i=-1;i<=1;i++) {
        block(13,choose(wood),0,2.6-i*.10,face+.87+i*.35,2.3,.15,.44,0,.26)
      }
      for(const r of [-1,1]) block(12,'#683936',r*1.03,1.23,face+1.12,.155,2.46,.155)
      lamp(1.04,1.93,face+1.46)
      block(8,'#9f948a',0,.084,face+.74,2.2,.165,1.37)
      block(8,'#b4a395',0,.044,face+1.61,2.67,.09,.49)
    }
  }
  // Foreground workshop, cottages around the lane and a distant mill.
  house(-4.62,-1.1,.27,5.5,4.85,4.05)
  house(6.69,-4,-.46,5.5,4.1,3.77)
  house(-10,-12,.05,5.9,5.2,3.9,false)
  house(-1.94,-15,-.15,5.48,4.1,3.75,false)
  house(10,-15,-.36,4.9,5,3.52,false)
  at(0,0)
  // Windmill and spars rotate as one rigid assembly.
  const mill = new T.Group()
  mill.name = 'Sails'
  hover.name = 'Waystone'
  mill.position.set(3.13,5.85,-20.1)
  scene.add(mill)
  part(pole,11,'#ecceae',3.13,3.04,-22,3.7,6.2,3.7)
  part(cone,1,'#784043',3.13,7.35,-22,4.65,3.39,4.65)
  for(let j=0;j<4;j++) {
    const arm=new T.Group()
    arm.rotation.z=j*PI/2
    for(const [a,b,w,h,c,name] of [[0,1.91,.13,4.27,'#573935','Oak beam'],[.38,2.44,.6,2.85,'#f2dfb6','Canvas sail']]){
      const m=new T.Mesh(box,new T.MeshStandardMaterial({color:c}))
      m.position.set(a,b,0)
      m.scale.set(w,h,.085)
      m.name = name
      m.userData.semanticId = a===0 ? 12 : 151
      arm.add(m)
    }
    mill.add(arm)
  }
  mill.userData.wizardIgnore=true
  part(pole,125,'#71412e',3.13,5.85,-20.05,.52,.55,.52,0,PI/2)
  // The ground and a winding causeway of individual stones.
  const floor = new T.Mesh(box,new T.MeshStandardMaterial({color:'#7da053',roughness:1}))
  floor.name = 'Turf'
  floor.userData.semanticId=62
  floor.scale.set(140,.14,140)
  floor.position.set(0,-.081,0)
  floor.receiveShadow=true
  floor.userData.wizardSurface=true
  scene.add(floor)
  for(let j=-28;j<21;j++) {
    const z=j*.72, center=.48*sin(z*.43)
    for(let k=0;k<5;k++) {
      const x=(k-2)*.91+center+(j%2)*.36+(rand()-.5)*.12
      const edge=Math.abs(k-2)===2
      if(edge && rand()<.18) continue
      block(7,choose(paving),x,.015+rand()*.015,z,.85+rand()*.04,.055,.63+rand()*.048,0,0,(rand()-.5)*.085)
    }
  }
  for(let i=0;i<20;i++) {
    const x=rand()*6-4.7,z=2+rand()*2
    if(x< -1.8) block(8,choose(paving),x,.029,z,.69,.065,.48,0,0,rand())
  }
  for(let side of [-1,1]) {
    for(let i=0;i<9;i++) {
      const z=12-i*2.12
      if(z<3 && z>-4) continue
      const x=side*(side===1?4.7:5.7)
      block(12,choose(wood),x,.65,z,.19,1.28,.19,0,0,.1)
      if(z>4 || z< -3.8) for(let h of [.47,1.01]) block(12,choose(wood),x,h,z-1.1,.15,.159,2.26,0,.02)
    }
  }
  // Buckets, crates and recessed iron hoops.
  for(const [x,z] of [[-2.1,2.26],[-2.85,2.85],[3.62,.55],[4.43,.64],[-6.34,1.97],[2.4,-9.6]]) {
    part(pole,182,'#914e31',x,.55,z,.84,1.06,.84,0,0,0,true)
    for(const y of [.2,.9,1.07]) part(pole,124,'#493d3e',x,y,z,.89,.096,.89)
    part(pole,13,'#d69857',x,1.10,z,.77,.073,.77)
  }
  for (const [x,z] of [[-4.66,4.75],[3.23,2.1],[-2.18,-6.21],[2.35,-12.3]]) {
    block(12,'#67412f',x,1.48,z,.16,3,.16)
    block(12,'#623d2a',x,2.94,z+.18,.18,.14,.7)
    lamp(x,2.5,z+.50)
    if(!lean && z>0) {
      const light=new T.PointLight('#ff9d43',0,5,1.8)
      light.position.set(x,2.17,z+.54)
      lights.push(light)
      scene.add(light)
    }
  }
  for(const [x,z,s,conifer] of [[-9,1,7.8,0],[-6.4,6.1,6.2,0],[7.34,4.5,6.5,0],[9,2,7,1],[1.5,-10.7,5.8,1],[-4.37,-6,6.5,1],[-11,-4.2,7.75,1],[8,-10,9,0],[-4.8,13,8,1],[4.7,14,7,0]]) tree(x,0,z,s,conifer)
  for(let i=0;i<(lean?53:102);i++){
    const a=rand()*tau, dist=16+rand()*27
    tree(cos(a)*dist,0,sin(a)*dist,3+rand()*6.5,rand()>.13)
  }
  for(let i=0;i<37;i++){
    const a=tau*i/37, dist=44+rand()*23, h=12+rand()*19,x=cos(a)*dist,z=sin(a)*dist
    part(sharp,41,choose(['#5c7182','#547282','#858b92','#748496']),x,h*.34,z,h*1.35,h,h*1.35,0,0,a)
    part(sharp,52,'#e8e5de',x,h*.738,z,h*.279,h*.21,h*.279,0,0,a)
  }
  for(let i=0;i<(lean?410:1150);i++){
    const x=(2.23+rand()*11)*(rand()>.5?1:-1), z=12-rand()*26
    if(i%4===0) {
      const s=.18+rand()*.64
      part(bush,63,choose(groundColors),x,.118,z,s,s*.87,s*1.08,rand())
    }
    const h=.124+rand()*.32
    part(sharp,61,choose(groundColors),x,h*.43,z,.095,h,.1,.4-rand()*.8)
    if(i%3===0) part(globe,72,choose(['#f9c059','#f9e9bd','#bb6483','#8385de','#fffce5']),x,h,z,.116,.126,.129)
  }
  for(const {shape,id,items,solid,glow} of batches.values()) {
    const mesh=new T.InstancedMesh(shape,material(id,glow),items.length)
    mesh.name = 'Village '+id
    mesh.userData.semanticId=id
    mesh.userData.symbolGrain=shape===box && [1,12,13].includes(id)
    mesh.userData.solid=solid
    mesh.userData.wizardIgnore = !solid && ![1,6,7,8,9,11,12,13,17,182].includes(id)
    mesh.castShadow = !lean && !glow && ![7,8,41,52,61,72].includes(id)
    mesh.receiveShadow = !glow
    items.forEach(([matrix,color],i)=>{
      mesh.setMatrixAt(i,matrix)
      mesh.setColorAt(i,tempColor.set(color))
    })
    things.add(mesh)
  }
  const gem = new T.Mesh(new T.OctahedronGeometry(.33),new T.MeshStandardMaterial({
    color:'#72eada',emissive:'#39a7cc',emissiveIntensity:1.4,metalness:.23,roughness:.13,flatShading:true
  }))
  gem.name='Soul gem'
  gem.userData.semanticId=222
  gem.scale.y=1.67
  const halo = new T.Mesh(new T.TorusGeometry(.59,.027,6,48),new T.MeshStandardMaterial({color:'#d8ac5d',metalness:.7,roughness:.35}))
  halo.name='Gold'
  halo.userData.semanticId=129
  hover.position.set(.65,1.98,-3.85)
  hover.add(gem,halo)
  hover.userData.wizardIgnore=true
  const sun=new T.DirectionalLight('#ffddab',2.82)
  sun.position.set(-14,23,12)
  sun.castShadow=!lean
  sun.shadow.mapSize.set(2048,2048)
  Object.assign(sun.shadow.camera,{left:-17,right:17,top:16,bottom:-16,near:.1,far:68})
  sun.shadow.normalBias=.024
  sun.shadow.bias=-.00031
  const ambient=new T.HemisphereLight('#c4e5ff','#db9c78',1.55)
  scene.add(sun,ambient)
  const colorHigh=new T.Color(),colorLow=new T.Color()
  const sky = new T.Mesh(new T.SphereGeometry(1,36,18),new T.ShaderMaterial({
    side:T.BackSide,depthWrite:false,toneMapped:false,glslVersion:T.GLSL3,
    uniforms:{topColor:{value:colorHigh},lowColor:{value:colorLow},night:{value:false}},
    vertexShader:`out vec3 bearing;
      void main(){
        bearing=position;
        vec4 pos=projectionMatrix*vec4(mat3(viewMatrix)*position,1.);
        gl_Position=pos.xyww;
      }`,
    fragmentShader:`in vec3 bearing;
      uniform vec3 topColor,lowColor;
      uniform bool night;
      void main(){
        vec3 d=normalize(bearing);
        vec3 col=mix(lowColor,topColor,smoothstep(.005,.78,d.y));
        vec3 sun=normalize(vec3(-.28,.40,-.93));
        float h=max(0.,dot(sun,d));
        col+=(night?vec3(.48,.61,.77):vec3(1.,.85,.63))*(pow(h,24.)*(night?.035:.20)+pow(h,230.)*(night?.17:.72)+smoothstep(.9979,.9983,h));
        if(night) {
          vec2 dots=d.xz*935./max(.064,d.y+.23);
          vec2 grid=floor(dots);
          vec3 p=fract(vec3(grid.xyx)*vec3(.1031,.103,.0973));
          p+=dot(p,p.yzx+33.33);
          float r=fract((p.x+p.y)*p.z);
          col+=vec3(.5,.79,1.)*step(.9965,r)*(1.-smoothstep(0.,.43,length(fract(dots)-.5)))*smoothstep(.05,.42,d.y);
        }
        gl_FragColor=vec4(col,1.);
        #include <colorspace_fragment>
      }`
  }))
  // The output is defined explicitly when using GLSL3 with Three's color chunks.
  sky.material.fragmentShader = 'layout(location=0) out vec4 skyColor;\n#define gl_FragColor skyColor\n'+sky.material.fragmentShader
  sky.frustumCulled=false
  sky.userData.skipStructure=sky.userData.wizardIgnore=true
  sky.renderOrder=-50
  scene.add(sky)
  scene.fog=new T.FogExp2('#c0d8dd',.022)
  function lighting(night) {
    ambient.color.set(night?'#8ab1fa':'#d8edff')
    ambient.groundColor.set(night?'#6a5987':'#e6b394')
    ambient.intensity=night?.46:1.49
    sun.color.set(night?'#98bafa':'#ffe4bd')
    sun.intensity=night?.65:2.44
    for(const l of lights) l.intensity=night?6.8:0
    for(const m of emissive) m.emissiveIntensity=night?1.34:.36
    colorHigh.set(night?'#16172e':'#247abb')
    colorLow.set(night?'#535785':'#d1e7f5')
    sky.material.uniforms.night.value=night
    scene.fog.color.set(night?'#454369':'#a5c6d8')
    scene.fog.density=night?.032:.021
  }
  lighting(false)
  return {
    lighting,
    canStand(x,z) {
      if(Math.abs(x)>14 || z< -18 || z>16) return false
      return !collider.some(o=>{
        const a=x-o.x,b=z-o.z
        return Math.abs(a*cos(o.angle)-b*sin(o.angle))<o.w+.23 && Math.abs(a*sin(o.angle)+b*cos(o.angle))<o.d+.23
      })
    },
    update(t) {
      mill.rotation.z=.37+t*.15
      hover.rotation.y=t*1.05
      hover.position.y=1.98+.103*sin(t*2.65)
      halo.rotation.x=.45+sin(t*.8)*.41
      gem.rotation.z=.226
    }
  }
}
