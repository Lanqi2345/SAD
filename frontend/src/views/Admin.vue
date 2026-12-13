<script setup lang="ts">
import { ref, watch } from 'vue'
import { message } from '../stores/notice'
import { api, errorMessage } from '../api'
import { account } from '../stores/account'
import type { Document, Place } from '../types'

const info = ref<{stats:Record<string,number>;users:{id:string;nickname:string;active:boolean;admin:boolean}[];
  feedback:{id:string;place_id:string;content:string}[]}>()
const places=ref<Place[]>([])
const documents=ref<Document[]>([])
const selected=ref('')
const error=ref('')
const placeJson=ref(JSON.stringify({id:'',city:'',name:'',category:'',suggested_stay:60},null,2))
const documentJson=ref(JSON.stringify({title:'',content:'',source:'',version:1,verified:false,facts:{}},null,2))
async function perform(action:()=>Promise<void>) {
  error.value=''
  try { await action() } catch (cause) { error.value=errorMessage(cause) }
}
async function load() {
  if (!account.value?.admin) { info.value=undefined; return }
  await perform(async()=>{ info.value=await api('/admin'); places.value=await api('/places') })
}
watch(account, load, {immediate:true})
watch(selected, () => void perform(async()=>{ documents.value=selected.value?await api('/places/'+selected.value+'/knowledge'):[] }))
async function savePlace() {
  await perform(async()=>{ const place=JSON.parse(placeJson.value) as Place; await api('/admin/places/'+encodeURIComponent(place.id),'PUT',place); await load(); message.success('地点已保存') })
}
async function saveDoc() {
  await perform(async()=>{ await api('/admin/places/'+selected.value+'/knowledge','POST',JSON.parse(documentJson.value)); documents.value=await api('/places/'+selected.value+'/knowledge'); message.success('资料版本已发布') })
}
</script>

<template>
  <main class="shell page stack">
    <h1>公共资料维护</h1><a-alert v-if="error" :message="error" type="error"/>
    <a-alert v-if="!account?.admin" message="需要管理员账号" type="warning"/>
    <template v-if="info">
      <section class="panel stack"><h2>平台统计</h2><a-space wrap><a-tag v-for="(total,key) in info.stats" :key="key">{{ key }} {{ total }}</a-tag></a-space></section>
      <section class="panel stack">
        <h2>地点与资料</h2>
        <a-select v-model:value="selected" :options="places.map(place=>({value:place.id,label:place.city+' · '+place.name}))" placeholder="选择地点"/>
        <a-button v-if="selected" @click="placeJson=JSON.stringify(places.find(place=>place.id===selected),null,2)">载入地点字段</a-button>
        <label>地点 JSON<a-textarea v-model:value="placeJson" :rows="7"/></label><a-button @click="savePlace">保存地点</a-button>
        <template v-if="selected">
          <label>资料版本 JSON<a-textarea v-model:value="documentJson" :rows="8"/></label><a-button @click="saveDoc">发布资料版本</a-button>
          <div v-for="doc in documents" :key="doc.id" class="section-line"><span>{{ doc.title }} · v{{ doc.version }}</span>
            <a-button @click="perform(async()=>{await api('/admin/knowledge/'+doc.id+'/index','POST');message.success('索引已更新')})">生成向量</a-button></div>
        </template>
      </section>
      <section class="panel stack"><h2>账号</h2><div class="section-line" v-for="user in info.users" :key="user.id">
        <span>{{ user.nickname }} · {{ user.active?'启用':'停用' }}</span>
        <a-button v-if="!user.admin" @click="perform(async()=>{await api('/admin/users/'+user.id,'PUT',{active:!user.active}); await load()})">{{ user.active?'停用':'启用' }}</a-button>
      </div></section>
      <section class="panel stack"><h2>待处理反馈</h2><a-empty v-if="!info.feedback.length" description="暂无反馈"/>
        <div class="section-line" v-for="item in info.feedback" :key="item.id"><span>{{ item.place_id }} · {{ item.content }}</span>
          <a-button @click="perform(async()=>{await api('/admin/feedback/'+item.id+'/resolve','PUT');await load()})">标记已处理</a-button></div>
      </section>
    </template>
  </main>
</template>
