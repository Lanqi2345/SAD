import { createApp } from 'vue'
import {
  Alert, Button, Checkbox, ConfigProvider, Drawer, Empty, Input, Modal,
  Popconfirm, Radio, Select, Space, Spin, Tabs, Tag,
} from 'ant-design-vue'
import 'ant-design-vue/dist/reset.css'
import App from './App.vue'
import router from './router'
import './assets/style.css'

const app = createApp(App)
for (const component of [Alert, Button, Checkbox, ConfigProvider, Drawer, Empty, Input, Modal,
  Popconfirm, Radio, Select, Space, Spin, Tabs, Tag]) app.use(component)
app.use(router).mount('#app')
