# 中药材种植溯源管理平台

种植户、质检员和采购商协作管理中药材从种源选育、田间管理、采收加工到流通溯源的全链条数据，确保每批药材可追溯至具体地块与农事操作。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/returns.py   退货串账核查与归属回执对账接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/return_receipt.py  退货归属回执（实物核验后签发，冻结发运→采购归属）
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 种源管理 | `seed_source` | 种源档案 | 品种名称、种源产地、供应单位 |
| 地块台账 | `plot` | 种植地块 | 地块编号、面积亩数、土壤类型 |
| 农事记录 | `cultivation` | 农事台账 | 操作类型、操作日期、使用农资 |
| 农药施用 | `pesticide` | 施药记录 | 农药名称、稀释倍数、施用面积 |
| 施肥管理 | `fertilizer` | 施肥记录 | 肥料名称、施用量、施用方式 |
| 灌溉排涝 | `irrigation` | 灌溉记录 | 灌溉方式、用水量、灌溉时段 |
| 生长观测 | `growth` | 观测记录 | 观测日期、株高厘米、叶片数 |
| 采收记录 | `harvest` | 采收批次 | 采收日期、采收部位、鲜重公斤 |
| 产地加工 | `processing` | 加工记录 | 加工方法、加工日期、成品名称 |
| 质量检测 | `quality_test` | 检测报告 | 检测项目、检测标准、检测结果 |
| 仓储管理 | `warehouse` | 入库记录 | 批次编号、入库数量、仓储条件 |
| 溯源码 | `trace_code` | 溯源码 | 溯源码号、关联批次、生成日期 |
| 认证管理 | `certification` | 认证档案 | 认证类型、认证机构、发证日期 |
| 采购订单 | `purchase` | 订单 | 采购商、药材品种、订购数量 |
| 出库发运 | `shipment` | 发运单 | 发运批次、承运单位、发运日期 |
| 退货处理 | `return_order` | 退货单 | 退货原因、退货数量、申请日期 |
| 退货归属回执 | `return_receipt` | 退货归属回执 | 回执编号、实退箱数、归属发运单、归属采购订单 |
| 行情监测 | `price_trend` | 行情数据 | 药材品种、市场报价、报价日期 |
| 产量年报 | `annual_output` | 年报统计 | 统计年度、总产量公斤、平均亩产 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 退货归属与串账防护

退货单同时引用「关联发运单 + 关联订单」，两者必须与发运单账中实际归属订单一致，
同一仓储批次不能替代订单关系（同车补报的两张订单只认发运单上的那一张）。

- **发起退货**：先核对发运实际归属，再按原签收证明核验实物交回，通过后由
  `return_receipt` 服务签发退货归属回执；一退货单一回执，重复发起返回同一张，不重复记退。
- **串账拦截**：发运 A 误填采购 B 时，「发起退货」直接拒绝，退货单不会变成已确认，
  也不会残留错挂采购号的回执。
- **历史错账**：`GET /api/returns/mismatches` 定位全部错挂组合（含原误挂单号）；
  `POST /api/returns/orders/{id}/correct` 只修正归属并留痕，不改动退货数量，
  也不向任何采购订单写金额或数量。
- **采购凭回执确认实退**：独立对账人可从 `GET /api/returns/purchase/{id}/receipts`
  查回归属本单的有效回执，或从 `GET /api/returns/receipts?consumed=false` 查回
  已实收待入账的箱（中断后重进仍可见）；`POST /api/returns/receipts/consume`
  只允许向回执载明的归属订单记退，归属不符拦截，重复确认幂等。
- **归属冻结**：回执签发后原发运补报/改单不能挪动其归属；回执不允许手工登记。
- 前端「串账核查与回执对账」工作台（路由 `/return-reconcile`）承载上述核查、修正与对账操作。
