/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  /** 凭证类模块禁止手工登记（如退货归属回执只能核验后由系统签发） */
  createDisabled?: boolean
  /** 列表可见但登记弹窗中只读/隐藏的字段（如系统回填的回执号） */
  readonlyFields?: string[]
  /** 待处理/已确认统计实际对应的状态名（默认取 statuses[1] 与“已确认”） */
  pendingStatus?: string
  confirmedStatus?: string
  /** 专属业务工作台路径（如退货串账核查与回执对账） */
  reconcilePath?: string
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

export type CrossModuleResult = {
  source: { module: string; id: number; entry: EntryRow | null }
  target_module: string
  link_field: string
  items: EntryRow[]
  count: number
}
