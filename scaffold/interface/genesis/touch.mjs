// City supplies the audited glyph vocabulary. Keep the motion adapter
// independent of the atlas loader so it also runs in a plain Node test.
import {MATERIALS} from 'city/renderer/materials.ts'
import {dynamics} from './touch-motion.mjs'
export {Contact} from './touch-motion.mjs'
export {MaterialField} from './material-fields.mjs'

export const materials={
  jelly:{levels:['.:','o0','Q8','M@W'],orient:'normal',...dynamics.jelly},
  water:{...MATERIALS.water,...dynamics.water},
  paper:{levels:['.\'','-+','/\\','%#M'],orient:'hash',...dynamics.paper},
  cloth:{...MATERIALS.fabric,...dynamics.cloth},
  fire:{...MATERIALS.energy,...dynamics.fire},
  crystal:{...MATERIALS.glass,...dynamics.crystal}
}
