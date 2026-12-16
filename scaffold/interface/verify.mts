import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
export function golden(file:string,value:string){
  assert.equal(value,readFileSync(new URL(file,import.meta.url),'utf8').replaceAll('\r',''))
}
