import {spawnSync} from 'node:child_process'
import {readdirSync} from 'node:fs'
import {fileURLToPath} from 'node:url'

const cwd=fileURLToPath(new URL('.',import.meta.url))
function check(args:string[]){
 const result=spawnSync(process.execPath,args,{cwd,stdio:'inherit'})
 if(result.error)throw result.error
 if(result.status!==0)throw Error('Failed '+args.join(' '))
}
const read=['--permission','--allow-fs-read=.']
const evidence=['step-003.json','controller-c.json','faults-after.jsonl'].map(name=>'--allow-fs-read=../../ledger/overseer/packets/HX-MASTER/a2/'+name)
check([...read,...evidence,'--allow-fs-read=../skills/site-preview-transfer/hive.capability.yaml','build.mts','--check'])
const tests=['check.mts',...readdirSync(cwd).filter(f=>/^test-.*\.mts$/.test(f)).sort()]
for(const file of tests)check([...read,...(file==='test-session15.mts'?evidence:[]),file])
if(!process.argv.includes('--headless-only'))check(['browser.cjs'])
console.log(tests.length+' offline checks passed. Browser '+(process.argv.includes('--headless-only')?'skipped':'passed')+'.')
