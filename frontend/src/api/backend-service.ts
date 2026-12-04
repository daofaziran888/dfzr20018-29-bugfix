import { fetchJson, postJson } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult, CrossModuleResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const result: PageResult = await fetchJson(`/api/${key}?${query}`)
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  return await postJson(`/api/${key}`, { values })
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  return await postJson(`/api/${key}/${id}/actions`, { action })
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await fetch(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  return await fetchJson('/api/overview')
}

/** 跨模块关联查询：查询 target 模块中引用 source 模块中 sourceId 的记录 */
export async function crossModuleQuery(
  sourceModule: string,
  sourceId: number,
  targetModule: string,
  linkField?: string,
): Promise<CrossModuleResult> {
  const params = new URLSearchParams()
  if (linkField) params.set('link_field', linkField)
  const query = params.toString()
  return await fetchJson(`/api/cross/${sourceModule}/${sourceId}/${targetModule}${query ? '?' + query : ''}`)
}

/** 查看模块的跨模块引用关系 */
export async function moduleReferences(module: string): Promise<{
  module: string
  entity: string
  references_out: Record<string, string>
  referenced_by: { module: string; via_field: string }[]
}> {
  return await fetchJson(`/api/refs/${module}`)
}

/** 全程链路追踪：从任意模块的记录出发，获取完整上下游链路 */
export async function traceEntryChain(
  module: string,
  entryId: number,
): Promise<{
  entry: { module: string; id: number; data: Record<string, unknown> }
  upstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  downstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  upstream_count: number
  downstream_count: number
}> {
  return await fetchJson(`/api/trace/${module}/${entryId}`)
}

export type ChainCheckReport = {
  _summary: { total_chains: number; total_errors: number; all_valid: boolean }
  [variety: string]: { entries: number; errors: string[]; status: string } | { total_chains: number; total_errors: number; all_valid: boolean }
}

/** 全链路完整性校验：检查所有三条业务链路的跨模块引用是否都有效 */
export async function checkChains(): Promise<ChainCheckReport> {
  return await fetchJson('/api/chains/check')
}

// ------------------------------------------------------------ 退货串账修复与回执对账

export type ReturnMismatch = {
  退货单: string
  退货单id: number
  关联发运单: string
  填写采购订单: string
  发运实际归属采购订单: string
  仓储批次: string
  退货数量: number
  当前状态: string
  已签发回执: string
}

export type ReturnReceipt = {
  id: number
  status: string
  登记编号: string
  回执编号: string
  实退箱数: number
  实退数量: number
  签发日期: string
  签收证明编号: string
  归属发运单: string
  归属采购订单: string
  入账订单: string
  入账日期: string
  入账经办人: string
  备注说明: string
  [field: string]: string | number | boolean
}

/** 定位历史错挂组合（含原误挂单号与发运实际归属） */
export async function listReturnMismatches(): Promise<{ total: number; items: ReturnMismatch[]; rule: string }> {
  return await fetchJson('/api/returns/mismatches')
}

/** 按发运实际归属修正错挂；只改归属留痕，不写数量/金额 */
export async function correctReturnAttribution(
  entryId: number,
  expectedPurchaseNo: string,
): Promise<ActionResult> {
  return await postJson(`/api/returns/orders/${entryId}/correct`, {
    expected_purchase_no: expectedPurchaseNo,
  })
}

/** 查回未消费的有效回执（中断重进仍能发现已实收待入账的箱） */
export async function listPendingReturnReceipts(): Promise<{ total: number; items: ReturnReceipt[] }> {
  return await fetchJson('/api/returns/receipts?consumed=false')
}

/** 独立对账人从采购订单接收/查回归属本单的回执 */
export async function receiptsForPurchase(entryId: number): Promise<{
  purchase: string
  total: number
  pending_count: number
  items: ReturnReceipt[]
  error?: string
}> {
  return await fetchJson(`/api/returns/purchase/${entryId}/receipts`)
}

/** 采购订单使用退货归属回执确认实退；归属不符由后端拦截，重复确认幂等 */
export async function consumeReturnReceipt(
  receiptNo: string,
  purchaseNo: string,
  operator = '采购对账人',
): Promise<ActionResult & { repeated?: boolean }> {
  return await postJson('/api/returns/receipts/consume', {
    receipt_no: receiptNo,
    purchase_no: purchaseNo,
    operator,
  })
}