import {direct} from './director.mts'
import {widget,bar,ring} from './widgets.mts'
import {replay} from './replay.mts'
const {final,caption}=replay(new URL('./fixture.json',import.meta.url),1797411605000)
const cursor={source:'overseer',run:'synthetic-15',task:'G1',attempt:0}
export const capture=[caption,bar(2,3,4),ring(),...[32,62,80].flatMap(cols=>
 [0,3].map(depth=>widget(direct(final,cursor,depth as 0|3,
 {cols,rows:24,kind:'desktop',plain:true,showsPrivate:true}),cols)))].join('\n')
