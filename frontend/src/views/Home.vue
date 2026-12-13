<template>
  <section class="hero">
    <div class="shell hero-grid">
      <div>
        <h1>下一站，由你决定</h1>
        <p>从旅行偏好、景点和预约出发，规划每日行程、查看交通路线，并在确认前随时调整。</p>
        <a-space wrap><RouterLink to="/trips/new"><a-button type="primary" size="large">创建旅行计划</a-button></RouterLink>
          <RouterLink to="/discover"><a-button size="large">发现景点</a-button></RouterLink></a-space>
      </div>
      <figure class="hero-picture"><div class="hero-photo"></div><figcaption>旅智行 · 自由行规划</figcaption></figure>
    </div>
  </section>
  <main class="shell page">
    <h2>探索目的地</h2>
    <div class="card-grid">
      <RouterLink class="panel city-card city-card-chengdu" :to="{path:'/discover',query:{city:'成都'}}"><div><h3>成都</h3><p>熊猫、川西街巷与盖碗茶</p></div><span aria-hidden="true">→</span></RouterLink>
      <RouterLink class="panel city-card city-card-shanghai" :to="{path:'/discover',query:{city:'上海'}}"><div><h3>上海</h3><p>历史建筑、街区与展览</p></div><span aria-hidden="true">→</span></RouterLink>
    </div>
  </main>
</template>
