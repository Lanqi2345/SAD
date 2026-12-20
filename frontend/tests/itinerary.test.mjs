import test from 'node:test'
import assert from 'node:assert/strict'
import ts from 'typescript'
import {readFileSync} from 'node:fs'
const source=readFileSync(new URL('../src/utils/itinerary.ts',import.meta.url),'utf8')
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}}).outputText
const {activityOptions,activityName,routeText,trafficTotal,hasVerifiedCoordinates,activityNotices,routeTone,placeFacts,cachedLocations,otherVisitDates}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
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


test('opening display uses verified travel-day hours before Amap weekly and query-day references',()=>{
 const location={source:'amap',poi_id:'poi',coordinates:[121,31],business:{opentime_week:'周一至周日 09:00-21:00',opentime_today:'10:00-18:00'},checked_at:'2026-12-20T10:00:00Z'}
 const facts={locations:{park:location},opening:{}}
 assert.equal(placeFacts('park',day,facts).opening,'参考开放时间（高德）：周一至周日 09:00-21:00')
 const weekday='5'
 facts.opening[`${day.date}/park`]=[{facts:{hours:{[weekday]:[{start:600,end:1020}]},closed_dates:[]}}]
 assert.equal(placeFacts('park',day,facts).opening,'10:00—17:00')
 facts.opening={}
 location.business.opentime_week=''
 assert.match(placeFacts('park',day,facts).opening,/查询当日营业时间参考.*2026-12-20.*10:00-18:00/)
 assert.ok(!placeFacts('park',day,facts).opening.includes(day.date))
 location.business={}
 assert.equal(placeFacts('park',day,facts).opening,'暂无开放时间信息')
})

test('cached hours are merged only for the same Amap POI and do not verify opening evidence',()=>{
 const base={locations:{park:{source:'amap',poi_id:'poi',coordinates:[121,31]}},opening:{}}
 const places=[{id:'park',name:'公园',map_poi:'poi',details:{source:'amap',checked_at:'2026-12-20',business:{opentime_week:'09:00-21:00'}}}]
 const merged=cachedLocations(base,places)
 assert.match(placeFacts('park',day,merged).opening,/参考开放时间（高德）/)
 assert.deepEqual(merged.opening,{})
 assert.equal(base.locations.park.business,undefined)
 places[0].map_poi='other'
 assert.equal(cachedLocations(base,places).locations.park.business,undefined)
})


test('building hours are not shown as the opening hours of an internal observation deck',()=>{
 const facts={locations:{park:{source:'amap',name:'城市大厦',poi_id:'building',business:{opentime_week:'全天'}}},
  activity_intents:[{id:'park',date:day.date,name:'城市大厦88层观光厅夜景'}]}
 assert.match(placeFacts('park',day,facts).opening,/具体场所开放时间待核实.*关联建筑.*全天.*不一定适用于具体场所/)
 facts.locations.park.name='城市大厦88层观光厅'
 assert.equal(placeFacts('park',day,facts).opening,'参考开放时间（高德）：全天')
})


test('temporary closure remains a risk notice, not a declaration about the travel date',()=>{
 const facts={locations:{park:{source:'amap',name:'城市纪念馆(暂停开放)',poi_id:'museum',coordinates:[121,31],business:{opentime_week:'09:00-17:00'}}},opening:{}}
 const display=placeFacts('park',day,facts)
 assert.match(display.opening,/参考开放时间（高德）/)
 assert.match(display.risk,/暂停开放.*实际旅行日期.*核实/)
 assert.equal(display.position,true)
 assert.deepEqual(facts.opening,{})
})

test('reference positioning identifies the parent without asserting the venue is verified',()=>{
 const facts={locations:{park:{source:'amap',name:'城市之巅观光厅',poi_id:'',position_reference:true,reference_name:'城市大厦',reference_poi_id:'building',venue_verified:false,coordinates:[121,31],reference_business:{opentime_today:'08:30-22:00'}}}}
 const display=placeFacts('park',day,facts)
 assert.match(display.opening,/具体场所开放时间待核实.*查询当日营业时间参考.*不一定适用于具体场所/)
 assert.match(display.positionNote,/参考坐标.*身份尚待核实/)
 assert.equal(display.position,true)
 assert.equal(facts.locations.park.venue_verified,false)
})


test('editing warns immediately about visits on other dates by activity ID or known POI',()=>{
 const days=[{date:'2027-04-03',activities:[{id:'park',kind:'visit'},{id:'rest',kind:'rest'}]},
  {date:'2027-04-04',activities:[{id:'other',kind:'visit'}]}]
 const places=[{id:'park',map_poi:'same-poi'},{id:'alias',map_poi:'same-poi'}]
 assert.deepEqual(otherVisitDates('park','2027-04-04',days,places),['2027-04-03'])
 assert.deepEqual(otherVisitDates('alias','2027-04-04',days,places),['2027-04-03'])
 assert.deepEqual(otherVisitDates('park','2027-04-03',days,places),[])
 assert.deepEqual(otherVisitDates('rest','2027-04-04',days,places),[])
 assert.deepEqual(otherVisitDates('new-place','2027-04-04',days,places),[])
})
