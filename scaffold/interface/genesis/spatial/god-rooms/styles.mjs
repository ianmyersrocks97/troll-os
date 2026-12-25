// All 24 vocabularies. Apart from rooms.mjs, because the World Tree's realms build from them and need no Home Room.
import {FIRST} from './styles-first.mjs'
import {SECOND} from './styles-second.mjs'

export const STYLES = Object.freeze({...FIRST, ...SECOND})
