import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import ReturnReconcileView from '@/views/ReturnReconcileView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 固定路径需置于动态段之前，避免被 /:moduleKey 抢先匹配
    { path: '/return-reconcile', name: 'return-reconcile', component: ReturnReconcileView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
