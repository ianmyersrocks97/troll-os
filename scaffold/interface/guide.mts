import {roles} from './profiles.mts'
import type {HiveEvent} from './replay.mts'
export const guide={
 plan:'I am Athena. Open Map and choose Campaign to see dependencies.',
 device:'I am Hermes. Resources shows what was measured and what is unknown.',
 craft:'I am Hephaestus. In Forge, choose Workbench and trace Alpha.',
 model3d:'I am Daedalus. Choose Object on the map to inspect the recorded part.',
 image:'I am Poseidon. Try the replacement writer in a copy. The original stays intact.',
 sound:'I am Apollo. Switch to Alpha export and jump to the encounter to try recovery.'
}
export function instruction(t:HiveEvent){
 if(!Object.hasOwn(guide,t.role))return 'Unknown role'
 return t.kind==='order'?'Choose Next to begin.':roles[t.role][2]+'  '+guide[t.role]
}
