import assert from 'node:assert/strict'
import test from 'node:test'
import {pixelGrid, stepWind} from '../../scaffold/interface/genesis/arena/pixels/frame.mjs'
import {paletteTexture, pixelPalette32, pixelPalette64} from '../../scaffold/interface/genesis/arena/pixels/palette.mjs'

test('logical presets have exact integer scaling at 16:9',()=>{
  assert.deepEqual(pixelGrid(1920,1080,270),{
    scale:4,baseWidth:480,baseHeight:270,offsetX:0,offsetY:0
  })
  assert.deepEqual(pixelGrid(1920,1080,360),{
    scale:3,baseWidth:640,baseHeight:360,offsetX:0,offsetY:0
  })
})

test('odd sizes and portrait split any excess across the viewport edges',()=>{
  for(const [w,h] of [[1091,681],[839,1627],[1170,2532],[387,844],[51,95],[1,1]]) {
    const {scale,baseWidth,baseHeight,offsetX,offsetY}=pixelGrid(w,h,270)
    assert.ok(Number.isInteger(scale) && scale>=1)
    assert.ok(baseWidth*scale>=w && baseHeight*scale>=h)
    assert.ok(baseWidth*scale-w<scale && baseHeight*scale-h<scale)
    assert.ok(Math.abs((baseWidth*scale-w) - 2*offsetX)<=1)
    assert.ok(Math.abs((baseHeight*scale-h) - 2*offsetY)<=1)
  }
})

test('wind holds each eighth second and restores the original shared uniform',()=>{
  const uTime={value:9.241}
  const foliage={userData:{pixelWind:true},uniforms:{uTime}}
  const other={userData:{},uniforms:{uTime}}
  const pending=[]
  stepWind({userData:{},material:[foliage,other]},pending)
  assert.equal(foliage.uniforms.uTime.value,9.125)
  assert.equal(other.uniforms.uTime.value,9.241)
  assert.equal(pending.length,1)
  pending.pop()()
  assert.equal(foliage.uniforms.uTime,uTime)
  uTime.value=9.25
  stepWind({userData:{arenaBlades:true},material:foliage},pending)
  assert.equal(foliage.uniforms.uTime.value,9.25)
  pending.pop()()
  assert.equal(foliage.uniforms.uTime,uTime)
})

test('palette LUT stores only exact palette colors',()=>{
  const DataTexture=class {
    constructor(data,width,height) { this.image={data,width,height} }
  }
  for(const colors of [pixelPalette32,pixelPalette64]) {
    const t=paletteTexture({DataTexture},colors)
    const {data,width,height}=t.image
    const valid=new Set(colors.map(c=>parseInt(c.slice(1),16)))
    assert.equal(width*height,32**3)
    assert.equal(valid.size,colors.length)
    const used=new Set()
    for(let i=0;i<data.length;i+=4) {
      const rgb=data[i]*65536+data[i+1]*256+data[i+2]
      assert.equal(data[i+3],255)
      assert.ok(valid.has(rgb))
      used.add(rgb)
    }
    assert.equal(used.size,valid.size)
  }
})
