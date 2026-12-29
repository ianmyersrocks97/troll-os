import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {materials,matchMaterial,resolveMaterial,encodeCatalog,rowForBlock,rowForArena} from '../../scaffold/interface/genesis/arena/ascii/semantic.mjs'
import {ASCII_MATERIAL_ROWS} from '../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'
import {BLOCKS} from '../src/world/room.js'
import {WALL,WINDOW,TRIM,STONE,WOOD,LAMP,LEAF,ROOF} from '../../scaffold/interface/genesis/arena/layout.mjs'
import {STRUCTURAL_MATERIALS, DEFAULT_REALM_ASCII_UNIFORMS, LIVE_REALM_PRESS_FRAGMENT} from '../src/world/realms/ascii-shader.js'

test('all 300 reference names, their documented aliases and material banks round-trip',()=>{
  const doc = readFileSync(new URL('../../scaffold/interface/genesis/arena/ascii/materials.md',import.meta.url),'utf8')
  const rows = Array.from(doc.matchAll(/^(\d+)\.\s+\*\*(.+?)\*\*:/gm))
  assert.equal(rows.length,300)
  assert.equal(materials.length,rows.length)
  const seen = new Set()
  for (let i=0;i<rows.length;i++) {
    const {name,aliases}=materials[i]
    assert.equal(Number(rows[i][1]),i+1)
    assert.equal(rows[i][2],name)
    assert.equal(matchMaterial(name),i,name)
    assert.equal(matchMaterial(name.toUpperCase()),i,name)
    for(const alias of aliases) assert.equal(matchMaterial(alias),i,alias)
    const material = {name:'Imported_'+name+' (Instance)'}
    const mesh = {material}
    assert.equal(resolveMaterial(mesh),i,material.name)
    assert.equal(resolveMaterial({material:{},userData:{semanticId:i+1}}),i)
    const bank = Math.floor(i/200), id=i%200
    assert.ok(id<=199)
    assert.equal(resolveMaterial({material:{userData:{material_id:id,materialBank:bank}}}),i)
    seen.add(bank+':'+id)
  }
  assert.equal(seen.size,300)
  assert.equal(matchMaterial('rough dungeon brick south'),205)
  assert.equal(matchMaterial(''),-1)
  assert.equal(matchMaterial('Unnamed.017'),-1)
  assert.equal(matchMaterial('wall_BroadleafForestCanopy.001'),62)
})
test('alphabet, orientation rules, atlas cells and scales are available for every referenced glyph',()=>{
  const {patterns,atlas} = encodeCatalog()
  assert.equal(patterns.length,300*32*4)
  assert.equal(atlas.length,128*192)
  assert.deepEqual(new Set(atlas),new Set([0,255]))
  const motifs = new Set()
  for(const [row,{glyphs,pattern,x,y}] of materials.entries()) {
    const start=row*32*4
    assert.ok(glyphs.length>0 && glyphs.length<=31)
    assert.ok(x>=1 && y>=1)
    assert.deepEqual(Array.from(patterns.slice(start,start+4)),[glyphs.length,pattern,x,y])
    motifs.add(pattern)
    for(const [j,char] of Array.from(glyphs).entries()) {
      const code=char.charCodeAt(0)
      assert.equal(patterns[start+4+j*4],code)
      let strokes=0
      for(let v=0;v<12;v++) for(let u=0;u<8;u++) {
        strokes += atlas[(Math.floor(code/16)*12+v)*128+(code%16)*8+u] > 0 ? 1 : 0
      }
      if(char===' ') assert.equal(strokes,0)
      else assert.ok(strokes>0 && strokes<96,'missing glyph '+char)
    }
  }
  assert.equal(motifs.size,16)
  assert.ok(materials[4].glyphs.includes('|') && materials[4].glyphs.includes('='))
})
test('per-slot and live texture protections, bad IDs, names and block mappings never spill to adjacent rows',()=>{
  const mesh = {name:'roof',userData:{},material:{name:'rough oak tree bark',userData:{}}}
  assert.equal(resolveMaterial(mesh),64)
  assert.equal(resolveMaterial(mesh,{name:'red brick'}),5)
  for(const key of ['map','normalMap','bumpMap','roughnessMap','metalnessMap','alphaMap','emissiveMap','displacementMap','aoMap','iridescenceThicknessMap','clearcoatNormalMap','sheenRoughnessMap','transmissionMap','transparent']) {
    mesh.material[key]={}
    assert.equal(resolveMaterial(mesh),-1,key)
    delete mesh.material[key]
    assert.equal(resolveMaterial(mesh),64)
  }
  for(const userData of [{material_id:-1},{semanticId:301},{semanticId:0},{semanticId:12.5},{material_id:100,materialBank:1},
    {material_id:200},{material_id:0,materialBank:-1},{semanticId:2,preserveTexture:true},{asciiClarityMarked:true}]) {
    assert.equal(resolveMaterial({...mesh,userData}),-1,JSON.stringify(userData))
  }
  const label={name:'red brick',uniforms:{albedoArt:{value:null}},userData:{semanticId:6}}
  for(const value of [{isTexture:true},[null,{isTexture:true}]]) {
    label.uniforms.albedoArt.value=value
    assert.equal(resolveMaterial(mesh,label),-1)
  }
  label.uniforms.albedoArt.value=null
  assert.equal(resolveMaterial(mesh,label),5)
  mesh.material.name='unclassified'
  assert.equal(resolveMaterial(mesh),0)
  assert.equal(rowForBlock.length,BLOCKS.length)
  for(let i=1;i<BLOCKS.length;i++) assert.ok(materials[rowForBlock[i]],BLOCKS[i].id)
})
test('every material carries the original Symbols alphabet alongside its structural glyphs',()=>{
  const {patterns}=encodeCatalog()
  const families=JSON.parse(readFileSync(new URL('../../scaffold/interface/genesis/arena/ascii/families.json',import.meta.url),'utf8'))
  assert.deepEqual(ASCII_MATERIAL_ROWS,families.map(({entries,...family})=>family))
  const expected=new Uint8Array(materials.length)
  for(const {id,entries} of families) for(const span of entries) {
    const [lo,hi]=Array.isArray(span)?span:[span,span]
    expected.fill(id,lo-1,hi)
  }
  for(const [i,{glyphs,family,name}] of materials.entries()) {
    assert.equal(family,expected[i],name)
    const {ramp,edges}=ASCII_MATERIAL_ROWS[family]
    for(let j=0;j<Math.max(16,glyphs.length);j++) {
      const offset=i*128+4+j*4
      assert.deepEqual([...patterns.slice(offset,offset+4)],
        [glyphs.charCodeAt(j)||0,family,(ramp+edges).charCodeAt(j)||0,255],name)
    }
  }
})

test('Symbols keeps its six families and adds the same 300 names to the existing public engine',()=>{
  assert.equal(STRUCTURAL_MATERIALS,materials)
  assert.equal(DEFAULT_REALM_ASCII_UNIFORMS.structuralMix,0)
  for(const formula of ['structuralInk(pixelUV,g','uInvProjection*vec4(pixelUV','planar(world,n)',
                        'fwidth(glyphUV)','textureLod(msdf','exp2(subdivision-level)','texelFetch(profiles','edgeSobel(','cellTone(','textureTone'])
    assert.ok(LIVE_REALM_PRESS_FRAGMENT.includes(formula),formula)
  for (const formula of ['at/aCell','pressFamily(sceneUV(cellCenter))','texelFetch(tRealmAtlas','mix(avgC,peakC,.32)'])
    assert.ok(LIVE_REALM_PRESS_FRAGMENT.includes(formula),formula)
  const {patterns}=encodeCatalog()
  const rows=new Set()
  for (let row=0;row<materials.length;row++) rows.add(patterns[row*128+5])
  assert.deepEqual(rows,new Set([0,1,2,3,4,5]))
  for(const [family,kind] of ['stone','water','foliage','metal','character','atmosphere'].entries()) {
    const mesh={material:{userData:{asciiMaterialKind:kind}}}
    const row=resolveMaterial(mesh)
    assert.ok(row>=0,kind)
    assert.equal(patterns[row*128+5],family,kind)
  }
})

test('the eight procedurally dressed Arena block kinds use their actual materials',()=>{
  const labels=[WALL,WINDOW,TRIM,STONE,WOOD,LAMP,LEAF,ROOF].map(k=>materials[rowForArena[k]].name)
  assert.deepEqual(labels,[
    'Running-Bond Red Brick','Glowing Mullioned Window','Brushed Steel','Rough Fieldstone Wall',
    'Timber Log Cabin Wall','Holy / Radiant Halo','Broadleaf Forest Canopy','Slate Roof Tiles'
  ])
})
