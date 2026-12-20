import test from 'node:test'
import assert from 'node:assert/strict'
import ts from 'typescript'
import {readFileSync} from 'node:fs'
async function load(path){const source=readFileSync(new URL(path,import.meta.url),'utf8');const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}}).outputText;return import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))}
const {saveDayPayload,preserveDirtyDays,canGenerateGuide}=await load('../src/utils/dayEditing.ts')
const {dayTitle}=await load('../src/utils/itinerary.ts')
const saved=[{date:'2027-04-03',activities:[{id:'park',kind:'visit',start:540,end:660}]},{date:'2027-04-04',activities:[{id:'campus',kind:'visit',start:540,end:660}]}]
test('saving one date does not save or discard another unsaved draft',()=>{
 const local=structuredClone(saved);local[0].activities[0].end=720;local[1].activities[0].end=780
 const payload=saveDayPayload(saved,local,['2027-04-03'])
 assert.equal(payload[0].activities[0].end,720)
 assert.equal(payload[1].activities[0].end,660)
 const refreshed=preserveDirtyDays(payload,local,{'2027-04-04':true})
 assert.equal(refreshed[1].activities[0].end,780)
 assert.equal(refreshed[0].activities[0].end,720)
 assert.equal(saved[0].activities[0].end,660)
})
test('daily title uses actual places after replacement, never stale AI prose',()=>{
 const places=[{id:'park',name:'望江楼公园'},{id:'campus',name:'四川大学'}]
 const day={date:'2027-04-03',activities:[...saved[0].activities,...saved[1].activities]}
 const report={framework:{days:[{theme:'武汉大学',reason:'AI修复用户想逛大学'}]},routes:{},locations:{}}
 assert.equal(dayTitle(day,places,report),'望江楼公园与四川大学')
 day.activities=day.activities.filter(a=>a.id!=='park')
 assert.equal(dayTitle(day,places,report),'四川大学')
})
test('guide entry requires the confirmed matching formal version and formal view',()=>{
 assert.equal(canGenerateGuide(undefined,1,'draft'),false)
 assert.equal(canGenerateGuide({confirmed_at:null,input_revision:1},1,'formal'),false)
 assert.equal(canGenerateGuide({confirmed_at:'confirmed',input_revision:1},1,'formal'),true)
 assert.equal(canGenerateGuide({confirmed_at:'confirmed',input_revision:1},2,'formal'),false)
 assert.equal(canGenerateGuide({confirmed_at:'confirmed',input_revision:1},1,'draft'),false)
})

test('simplified request payload excludes old hotel and boundary preferences',async()=>{
 const {tripPayload}=await load('../src/types/index.ts')
 const payload=tripPayload({name:'成都旅行',city:'成都',first:'2026-12-20',last:'2026-12-21',
   start:540,end:1200,style:'packed',interests:['历史文化','校园'],request:'逛大学',
   choices:{park:'preferred'},choice_order:['park'],fixed:[],arrival:1190,departure:545,
   travelers:8,budget:50,accommodation:'旧酒店'})
 assert.deepEqual(payload.interests,['历史文化','校园'])
 assert.equal(payload.request,'逛大学');assert.equal(payload.style,'packed')
 assert.equal(payload.choices.park,'preferred')
 for(const key of ['arrival','departure','travelers','budget','accommodation'])assert.ok(!(key in payload))
})
