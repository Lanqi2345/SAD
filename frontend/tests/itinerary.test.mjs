import test from 'node:test'
import assert from 'node:assert/strict'
import ts from 'typescript'
import {readFileSync} from 'node:fs'
const source=readFileSync(new URL('../src/utils/itinerary.ts',import.meta.url),'utf8')
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}}).outputText
const {activityOptions,activityName,routeText,trafficTotal,hasVerifiedCoordinates,activityNotices,routeTone}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
const day={date:'2027-04-03',activities:[{id:'pending-123',kind:'visit',start:540,end:660},{id:'park',kind:'visit',start:720,end:840}]}
const report={activity_places:{'pending-123':{id:'pending-123',name:'人民公园·鹤鸣茶社'}},routes:{}}
test('temporary activity has a named select option and keeps its identity when moved or locked',()=>{
 assert.equal(activityName('pending-123',[],report),'人民公园·鹤鸣茶社')
 assert.deepEqual(activityOptions([], [day],report)[0],{value:'pending-123',label:'人民公园·鹤鸣茶社'})
 const moved={...day,date:'2027-04-04',activities:[{...day.activities[0],locked:true}]}
 assert.equal(activityOptions([], [moved],report)[0].label,'人民公园·鹤鸣茶社')
 assert.ok(!activityName('pending-missing',[],report).includes('pending-'))
})
test('unknown, AI estimate and Amap totals use the same text and never default missing traffic to zero',()=>{
 assert.equal(routeText(),'交通时间待确认')
 assert.equal(routeText({minutes:null,source:'unknown'}),'交通时间待确认')
 assert.equal(routeText({minutes:0,source:'ai_estimate'}),'交通时间待确认')
 assert.equal(routeText({minutes:35,source:'ai_estimate',verified:false}),'预计35分钟（估算）')
 assert.equal(trafficTotal(day,report).total,null)
 report.routes['2027-04-03/pending-123/park']={minutes:35,source:'ai_estimate',verified:false}
 assert.equal(trafficTotal(day,report).estimated,1)
 report.routes['2027-04-03/pending-123/park']={minutes:18,source:'amap',verified:true}
 assert.equal(trafficTotal(day,report).total,18)
 assert.equal(routeText(report.routes['2027-04-03/pending-123/park']),'预计18分钟')
})

test('map accepts only reliable Amap coordinates',()=>{
 assert.equal(hasVerifiedCoordinates({source:'ai_proposal',coordinates:[104,30]}),false)
 assert.equal(hasVerifiedCoordinates({source:'amap',verified:false,coordinates:[104,30]}),false)
 assert.equal(hasVerifiedCoordinates({source:'amap',coordinates:[999,30]}),false)
 assert.equal(hasVerifiedCoordinates({source:'amap',coordinates:[104,30]}),true)
})

test('ordinary facts become one grey note and traffic appears only at next-stop information',()=>{
 const issues=['location','place_verification','opening_unknown','business_unknown','route_unknown','route_reference'].map(code=>({key:code,code,severity:'unverified',place_id:'a',message:code}))
 const notes=activityNotices(issues,'a',i=>i.message)
 assert.equal(notes.length,1)
 assert.equal(notes[0].severity,'unverified')
 assert.ok(notes[0].text.includes('位置')&&notes[0].text.includes('开放时间'))
 assert.ok(!notes[0].text.includes('route'))
 assert.equal(routeTone(undefined),'muted')
 assert.equal(routeTone({source:'ai_estimate',minutes:20}),'muted')
 assert.equal(routeTone(undefined,'error'),'activity-error')
 assert.equal(routeTone({source:'amap',minutes:120},'warning'),'activity-issue')
})
