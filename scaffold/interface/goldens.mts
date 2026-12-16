import {profiles,presenter,roles} from './profiles.mts'
import {portraits,reactions} from './poses.mts'
import {journeys} from './journeys.mts'
import {resource,resources} from './resources.mts'
import {inventory} from './inventory.mts'
import {workbench} from './graph.mts'
import {recipeBook} from './recipes.mts'
import {campaign} from './campaign.mts'
import {stationView} from './stations.mts'
import {replay} from './replay.mts'
import {Grid} from './widgets.mts'
const run=replay(new URL('forge.json',import.meta.url),1797411607000)
const names=Object.keys(roles) as (keyof typeof roles)[]
const levels=Object.keys(profiles) as (keyof typeof profiles)[]
const grid=new Grid(3,1)
grid.text(0,0,'[+]',{flags:2})
export const snapshots=[
 run.caption,...levels.flatMap(level=>names.map(role=>JSON.stringify(presenter(level,role)))),
 ...Object.values(portraits).map(lines=>lines.join('\n')),...Object.values(reactions),
 ...Object.values(journeys),...resources.map(resource),inventory(0),workbench('All',false,false),
 recipeBook(),campaign(run.final),...run.frames.map(stationView),JSON.stringify(grid.cells)
].join('\n').split('\n').map(s=>s.trimEnd()).join('\n')
