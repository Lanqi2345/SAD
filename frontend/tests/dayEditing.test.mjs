import test from 'node:test'
import assert from 'node:assert/strict'
import ts from 'typescript'
import {readFileSync} from 'node:fs'
async function load(path){const source=readFileSync(new URL(path,import.meta.url),'utf8');const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}}).outputText;return import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))}
const {saveDayPayload,preserveDirtyDays,canGenerateGuide,activityTimeCheck,replanDayPayload,applyDayReplan}=await load('../src/utils/dayEditing.ts')
const {dayTitle,sightseeingActivities,cachedLocations,placeFacts}=await load('../src/utils/itinerary.ts')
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

test('unsaved day draft and locks feed replan, result changes only that day; failure retains input',()=>{
 const local=structuredClone(saved);local[0].activities[0].end=720;local[0].activities[0].locked=true
 local[1].activities[0].end=900
 const payload=replanDayPayload(saved,local,local[0].date)
 assert.equal(payload[0].activities[0].end,720);assert.equal(payload[0].activities[0].locked,true)
 assert.deepEqual(payload[1],saved[1])
 const result=applyDayReplan(local,[{...local[0],activities:[...local[0].activities,{id:'new',kind:'visit',start:800,end:900}]}],local[0].date)
 assert.equal(result[0].activities.length,2);assert.deepEqual(result[1],local[1])
 assert.equal(local[0].activities.length,1);assert.equal(local[0].activities[0].end,720)
})

test('time input errors are local; editable overlap is advisory; auxiliary items do not count',()=>{
 const d={date:'2027-04-03',activities:[{id:'a',kind:'visit',start:540,end:600},
   {id:'b',kind:'visit',start:700,end:760,locked:true},{id:'c',kind:'visit',start:900,end:960},
   {id:'lunch',kind:'rest',start:780,end:825},{id:'break',kind:'rest',start:840,end:870}]}
 assert.equal(sightseeingActivities(d).length,3)
 assert.equal(sightseeingActivities({...d,activities:[...d.activities,{id:'meal-poi',kind:'visit',start:1000,end:1050}]},
   {activity_intents:[{id:'meal-poi',date:d.date,activity_type:'meal'}]}).length,3)
 const out=activityTimeCheck({...d.activities[0],start:510,end:1090},d,540,1080)
 assert.ok(out.start[0].includes('09:00'));assert.ok(out.end[0].includes('18:00'))
 assert.equal(activityTimeCheck({id:'new',start:730,end:780},d,540,1080).blocking.length,0)
 assert.ok(activityTimeCheck({id:'new',start:730,end:780},d,540,1080).saveBlocking.length)
 assert.ok(activityTimeCheck({id:'new',start:730,end:780,locked:true},d,540,1080).blocking.some(t=>t.includes('锁定')))
 const overlap=activityTimeCheck({id:'new',start:570,end:620},d,540,1080)
 assert.equal(overlap.blocking.length,0);assert.ok(overlap.advice[0].includes('重新规划'))
 assert.ok(activityTimeCheck({id:'new',start:600,end:600},d,540,1080).blocking.length)
})

test('reliable cached POI restores markers without promoting pending POIs or unknown opening facts',()=>{
 const d={date:'2027-04-03',activities:[{id:'park',kind:'visit',start:540,end:660}]}
 const report={locations:{pending:{name:'待确认景点',verified:false,source:'ai_proposal'}},routes:{},opening:{
   '2027-04-03/park':[{facts:{hours:{'5':[{start:540,end:1080}]},closed_dates:[]}}]}}
 const p={id:'park',name:'城市公园',map_poi:'real-poi',details:{source:'amap',checked_at:'2027-04-03',address:'真实地址',coordinates:[104,30]}}
 const merged=cachedLocations(report,[p])
 assert.equal(placeFacts('park',d,merged).position,true)
 assert.equal(placeFacts('park',d,merged).opening,'09:00—18:00')
 assert.equal(placeFacts('park',d,merged).address,'真实地址')
 assert.equal(placeFacts('pending',d,merged).position,false)
 assert.equal(placeFacts('pending',d,merged).opening,'暂无开放时间信息')
 assert.equal(report.locations.park,undefined)
})
