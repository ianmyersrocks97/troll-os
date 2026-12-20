// Build-time interchange contract for this exact visual pack. The runtime
// additionally checks raw duplicate keys, scalar values and the current room.
import {readFileSync, writeFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {LOCAL_PACK} from './boards.mjs'
import {parseBeat, STAGE_MODES, v2Actions, zooms} from './beat.mjs'
import {SPATIAL_ALIASES, WORLD_THEMES} from './world.mjs'
import v1 from './stagebeat-v1.json' with {type: 'json'}

const choices = values => ({type:'string', enum:[...new Set(values)]})
const onlyFor = (action,key) => ({
  if:{properties:{action:{const:action}}},
  then:{required:[key]}, else:{not:{required:[key]}}
})

export function visualSchema(pack){
  if(!Array.isArray(pack)||!pack.length)throw Error('No admitted visual pack')
  // Let production admission check duplicate pairs, unsafe keys and sizes.
  const {god_id, room_id}=pack[0]
  const result=parseBeat({version:2,action:'STAGE_INTRO',god_id,room_id,
    camera_shot:'DESK_MEDIUM',emotion_index:0,dialogue:''},{pack})
  if(!result.ok)throw Error('Invalid visual pack')
  const bindings=Object.groupBy(pack,row=>JSON.stringify([row.god_id,...row.props]))
  const pairs=Object.values(bindings).map(group=>({properties:{
    god_id:{const:group[0].god_id},
    room_id:choices(group.map(r=>r.room_id)),
    prop_id:group[0].props.length?choices(group[0].props):false
  }}))
  return {
    $schema:'https://json-schema.org/draft/2020-12/schema',
    title:'Genesis Home Room · StageBeat v2',
    type:'object',additionalProperties:false,
    required:['version',...v1.required],
    properties:{
      version:{type:'integer',const:2},action:choices(v2Actions),
      god_id:choices(pack.map(r=>r.god_id)), room_id:choices(pack.map(r=>r.room_id)),
      emotion_index:v1.properties.emotion_index,camera_shot:v1.properties.camera_shot,
      dialogue:{...v1.properties.dialogue,not:{pattern:'[\\u0000-\\u0008\\u000b\\u000c\\u000e-\\u001f\\u007f-\\u009f\\ud800-\\udfff]|<\\s*/?\\s*[a-zA-Z!?]'}},
      place:choices(zooms),realm:choices(SPATIAL_ALIASES),theme:choices(WORLD_THEMES),
      mode:choices(STAGE_MODES),prop_id:{type:'string'}
    },
    allOf:[onlyFor('SET_MODE','mode'),onlyFor('ADD_PROP','prop_id'),{oneOf:pairs}]
  }
}

if(process.argv[1]&&resolve(process.argv[1])===import.meta.filename){
  const dest=new URL('./stagebeat-v2.json',import.meta.url)
  const result=JSON.stringify(visualSchema(LOCAL_PACK),null,2)+'\n'
  if(process.argv.includes('--check')){
    if(readFileSync(dest,'utf8').replaceAll('\r\n','\n')!==result)throw Error('Regenerate StageBeat v2')
  }else writeFileSync(dest,result)
  console.log('StageBeat v2',LOCAL_PACK.length,'room bindings')
}
