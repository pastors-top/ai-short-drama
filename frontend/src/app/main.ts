import { createApp } from 'vue'
import App from './App.vue'
import router from './router/index'
import '@/shared/styles/tokens.css'
import '@/shared/styles/bento.css'
import '@/shared/styles/workbench.css'

createApp(App).use(router).mount('#app')
