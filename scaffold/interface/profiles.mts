export const roles = {
 craft:['Hephaestus','Craft','[=T=]'],image:['Poseidon','Image','~^^^~'],
 model3d:['Daedalus','3D','< ><>'],plan:['Athena','Plan','(oVo)'],
 device:['Hermes','Devices','<(o)>'],sound:['Apollo','Sound','(III)']
}
export const profiles={
 butler:{name:'Butler',bodyText:'name',voice:'one',maxLobes:1,canMorph:false,canSplit:false},
 genie:{name:'Trollie',bodyText:'live',voice:'one',maxLobes:4,canMorph:true,canSplit:true},
 pantheon:{name:'Pantheon',bodyText:'own-name',voice:'per-character',maxLobes:6,canMorph:true,canSplit:true}
}
for(const value of [...Object.values(roles),...Object.values(profiles)])Object.freeze(value)
Object.freeze(roles);Object.freeze(profiles)
export function presenter(level:keyof typeof profiles,role:keyof typeof roles,home=false){
 const own=level==='pantheon'&&!home
 return {id:own?role:'self',name:own?roles[role][0]:profiles[level].name,
  pose:own?roles[role][2]:level==='butler'?'( o )':'((o))'}
}
