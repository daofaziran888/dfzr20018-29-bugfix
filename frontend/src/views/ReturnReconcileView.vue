<template>
  <section class="page" data-module="return-reconcile">
    <header class="page-head">
      <div>
        <h2>退货串账核查与回执对账</h2>
        <p class="page-desc">
          以发运单账中采购归属为权威核对退货：同仓批不能替代订单关系；只有实际交回的箱才记退，
          采购订单凭退货归属回执确认实退，重复确认返回同一张回执。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="reload-reconcile" type="button" @click="reloadAll">刷新核查</button>
      </div>
    </header>

    <p v-if="message" class="page-desc" :class="messageOk ? '' : 'error-text'" data-testid="reconcile-message">
      {{ message }}
    </p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">待核查错挂组合</span>
        <strong class="stat-value" data-testid="stat-mismatch">{{ mismatches.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">未消费有效回执（已实收待入账）</span>
        <strong class="stat-value" data-testid="stat-pending">{{ pendingReceipts.length }}</strong>
      </article>
    </div>

    <h3>一、历史错挂定位与修正</h3>
    <div class="table-scroll">
      <table class="data-table" data-testid="mismatch-table">
        <thead>
          <tr>
            <th>退货单</th><th>关联发运单</th><th>原误挂采购订单</th>
            <th>发运实际归属采购订单</th><th>同仓批</th><th>退货数量</th>
            <th>当前状态</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in mismatches" :key="item.退货单" :data-testid="`mismatch-${item.退货单}`">
            <td>{{ item.退货单 }}</td>
            <td>{{ item.关联发运单 }}</td>
            <td class="error-text">{{ item.填写采购订单 }}</td>
            <td>{{ item.发运实际归属采购订单 }}</td>
            <td>{{ item.仓储批次 }}</td>
            <td>{{ item.退货数量 }}</td>
            <td>{{ item.当前状态 }}</td>
            <td class="row-actions">
              <button
                class="link"
                type="button"
                :data-testid="`correct-${item.退货单}`"
                @click="correct(item)"
              >
                按发运归属修正为{{ item.发运实际归属采购订单 }}
              </button>
            </td>
          </tr>
          <tr v-if="!mismatches.length">
            <td colspan="8" class="empty-state">未发现退货归属与发运账中订单不一致的组合</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="page-desc">修正仅改写归属并留痕（保留原误挂单号），不改动退货数量，也不向任何采购订单写金额或数量。</p>

    <h3>二、待入账退货归属回执（中断后重进仍可查回）</h3>
    <div class="table-scroll">
      <table class="data-table" data-testid="pending-receipt-table">
        <thead>
          <tr>
            <th>回执编号</th><th>原签收证明</th><th>归属发运单</th><th>归属采购订单</th>
            <th>实退箱数</th><th>实退数量</th><th>签发日期</th><th>确认实退</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="receipt in pendingReceipts" :key="receipt.回执编号" :data-testid="`receipt-${receipt.回执编号}`">
            <td>{{ receipt.回执编号 }}</td>
            <td>{{ receipt.签收证明编号 }}</td>
            <td>{{ receipt.归属发运单 }}</td>
            <td>{{ receipt.归属采购订单 }}</td>
            <td>{{ receipt.实退箱数 }}</td>
            <td>{{ receipt.实退数量 }}</td>
            <td>{{ receipt.签发日期 }}</td>
            <td class="row-actions">
              <input
                v-model="consumeTargets[receipt.回执编号]"
                class="consume-input"
                :data-testid="`consume-po-${receipt.回执编号}`"
                :placeholder="`记退订单（默认${receipt.归属采购订单}）`"
              />
              <button
                class="link"
                type="button"
                :data-testid="`consume-${receipt.回执编号}`"
                @click="consume(receipt)"
              >
                凭回执确认实退
              </button>
            </td>
          </tr>
          <tr v-if="!pendingReceipts.length">
            <td colspan="8" class="empty-state">没有待入账回执，已交回的箱均已记退</td>
          </tr>
        </tbody>
      </table>
    </div>

    <h3>三、独立对账人从采购订单查回归属回执</h3>
    <form class="filter-bar" @submit.prevent="loadPurchaseReceipts">
      <label class="filter-item">
        <span>采购订单记录 id</span>
        <input v-model="purchaseId" data-testid="purchase-id-input" placeholder="如 1 对应 PURC-001" />
      </label>
      <button class="btn primary" data-testid="query-purchase-receipts" type="submit">查回本单回执</button>
    </form>
    <div v-if="purchaseView" class="table-scroll">
      <p class="page-desc" data-testid="purchase-view-head">
        订单 {{ purchaseView.purchase }} 共 {{ purchaseView.total }} 张回执，其中待入账 {{ purchaseView.pending_count }} 张；
        非本单归属的回执不会出现。
      </p>
      <table class="data-table" data-testid="purchase-receipt-table">
        <thead>
          <tr><th>回执编号</th><th>归属发运单</th><th>实退箱数</th><th>实退数量</th><th>状态</th><th>入账订单</th></tr>
        </thead>
        <tbody>
          <tr v-for="receipt in purchaseView.items" :key="receipt.回执编号">
            <td>{{ receipt.回执编号 }}</td>
            <td>{{ receipt.归属发运单 }}</td>
            <td>{{ receipt.实退箱数 }}</td>
            <td>{{ receipt.实退数量 }}</td>
            <td>{{ receipt.status }}</td>
            <td>{{ receipt.入账订单 || '—' }}</td>
          </tr>
          <tr v-if="!purchaseView.items.length">
            <td colspan="6" class="empty-state">该订单没有归属回执</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  consumeReturnReceipt,
  correctReturnAttribution,
  listPendingReturnReceipts,
  listReturnMismatches,
  receiptsForPurchase,
} from '@/api/backend-service'
import type { ReturnMismatch, ReturnReceipt } from '@/api/backend-service'

const mismatches = ref<ReturnMismatch[]>([])
const pendingReceipts = ref<ReturnReceipt[]>([])
const consumeTargets = ref<Record<string, string>>({})
const purchaseId = ref('1')
const purchaseView = ref<Awaited<ReturnType<typeof receiptsForPurchase>> | null>(null)
const message = ref('')
const messageOk = ref(true)

function notify(text: string, ok = true) {
  message.value = text
  messageOk.value = ok
}

async function reloadAll() {
  try {
    const [mismatchPayload, receiptPayload] = await Promise.all([
      listReturnMismatches(),
      listPendingReturnReceipts(),
    ])
    mismatches.value = mismatchPayload.items
    pendingReceipts.value = receiptPayload.items
  } catch (error) {
    notify(error instanceof Error ? error.message : '核查数据读取失败', false)
  }
}

async function correct(item: ReturnMismatch) {
  try {
    const result = await correctReturnAttribution(item.退货单id, item.发运实际归属采购订单)
    if (!result.ok) throw new Error(result.message)
    notify(`退货单 ${item.退货单} 已按发运 ${item.关联发运单} 实际归属修正为 ${item.发运实际归属采购订单}，原误挂单号已留痕`)
    await reloadAll()
  } catch (error) {
    notify(error instanceof Error ? error.message : '修正失败', false)
  }
}

async function consume(receipt: ReturnReceipt) {
  const target = consumeTargets.value[receipt.回执编号]?.trim() || receipt.归属采购订单
  try {
    const result = await consumeReturnReceipt(receipt.回执编号, target)
    if (!result.ok) throw new Error(result.message)
    notify(result.message)
    await reloadAll()
    await loadPurchaseReceipts()
  } catch (error) {
    notify(error instanceof Error ? error.message : '回执确认失败', false)
  }
}

async function loadPurchaseReceipts() {
  const id = Number(purchaseId.value)
  if (!Number.isInteger(id) || id <= 0) {
    notify('请输入有效的采购订单记录 id', false)
    return
  }
  try {
    purchaseView.value = await receiptsForPurchase(id)
    if (purchaseView.value.error) notify(purchaseView.value.error, false)
  } catch (error) {
    notify(error instanceof Error ? error.message : '订单回执查询失败', false)
  }
}

onMounted(reloadAll)
</script>

<style scoped>
h3 {
  margin: 18px 0 8px;
  font-size: 15px;
}
.consume-input {
  width: 150px;
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 4px 6px;
}
</style>
