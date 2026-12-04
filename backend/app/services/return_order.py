"""退货处理领域服务：以发运单账中采购归属为准核对退货单，串账组合禁止发起退货。

修复要点：
- 退货单同时引用「发运单 + 采购订单」时，采购订单必须与发运单账中实际归属订单一致；
  同一仓储批次不能替代订单关系（同车补报两张订单只认发运单上的那一张）。
- 「发起退货」不再盲目变成已确认：先核对归属，再按原签收证明核验实物交回，
  通过后由退货归属回执服务签发回执；一单一回执，重复发起返回同一张。
- 历史错挂组合可经 list_mismatches 定位（含原误挂单号），correct_attribution
  只修正归属并留痕，不改动任何退货数量，也不向任何采购单写金额或数量。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.return_receipt import ReturnReceiptService
from app.store import store


class ReturnOrderService(BaseModuleService):
    MODULE = "return_order"
    ENTITY = "退货单"
    OPERATION_TERM = "发起退货"
    LIST_FIELDS = [
        "退货原因", "退货数量", "申请日期", "处理结果", "登记编号",
        "负责人", "生效版本", "备注说明",
        "关联发运单", "关联订单", "退货归属回执",
    ]
    REQUIRED_FIELDS = ["退货原因", "退货数量", "申请日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发起退货": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None

    def __init__(self) -> None:
        self.receipts = ReturnReceiptService()

    # ------------------------------------------------------------ 归属核对
    def _attribution_error(self, values: dict[str, Any]) -> str | None:
        """核对实际发运与账中采购归属：发运单账中订单才是退货的权威归属。"""
        shipment_no = values.get("关联发运单")
        purchase_no = values.get("关联订单")
        if not shipment_no or not purchase_no:
            return None
        shipment = store.find_by_field("shipment", "登记编号", str(shipment_no))
        if shipment is None:
            return None  # 引用存在性由跨模块校验统一报错
        owned_purchase = str(shipment.get("关联订单") or "")
        if str(purchase_no) != owned_purchase:
            warehouse_no = shipment.get("关联仓储批次") or "未知批次"
            return (
                f"串账拦截：发运单 {shipment_no} 账中实际归属采购订单 {owned_purchase}，"
                f"退货单填写的 {purchase_no} 与其不一致；同仓批 {warehouse_no} "
                "不能替代订单关系，请按发运实际归属修正后再发起退货"
            )
        return None

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        shipment_no = values.get("关联发运单")
        if shipment_no and store.find_by_field("shipment", "登记编号", str(shipment_no)) is None:
            errors.append(f"发运单 {shipment_no} 不存在")
        purchase_no = values.get("关联订单")
        if purchase_no and store.find_by_field("purchase", "登记编号", str(purchase_no)) is None:
            errors.append(f"采购订单 {purchase_no} 不存在")

        attribution = self._attribution_error(values)
        if attribution:
            errors.append(attribution)

        raw_qty = values.get("退货数量")
        if raw_qty not in (None, ""):
            try:
                if int(float(raw_qty)) <= 0:
                    errors.append("退货数量必须大于 0：只有实际交回的箱才记退")
            except (TypeError, ValueError):
                errors.append("退货数量必须是数字")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action == "发起退货":
            # 已持回执的退货单归属已随实物核验冻结，原发运补报改单不得再挪动
            if entry.get("退货归属回执"):
                return None
            shipment_no = entry.get("关联发运单")
            if not shipment_no:
                return f"缺少关联发运单，无法按原签收证明核验实物，无法{action}"
            shipment = store.find_by_field("shipment", "登记编号", str(shipment_no))
            if shipment is None:
                return f"发运单 {shipment_no} 不存在，无法{action}"
            if shipment.get("status") != "已确认":
                return (
                    f"发运单 {shipment_no} 状态为 {shipment.get('status')}，"
                    "尚无原签收证明可核验实物，无法发起退货"
                )
            purchase_no = entry.get("关联订单")
            if not purchase_no:
                return "缺少关联订单，无法核对退货归属"
            purchase = store.find_by_field("purchase", "登记编号", str(purchase_no))
            if purchase is None:
                return f"采购订单 {purchase_no} 不存在，无法{action}"
            if purchase.get("status") != "已确认":
                return (
                    f"采购订单 {purchase_no} 状态为 {purchase.get('status')}，"
                    "对账关系尚未确认，无法发起退货"
                )
            attribution = self._attribution_error(entry)
            if attribution:
                return attribution
        return None

    # ------------------------------------------------------------ 发起退货
    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        # 发起退货走「归属核对 → 实物核验 → 签发回执」的专属流程，其余动作沿用基类
        if action != "发起退货":
            current = store.find(self.MODULE, entry_id)
            if current is not None and current.get("退货归属回执"):
                # 回执已随实物核验签发并冻结归属，任何会回退/改挂单据状态的动作都拦截，
                # 避免出现「回执已冻结、退货单却退回待确认/撤回」的不一致
                return None, (
                    f"退货单已签发归属回执 {current.get('退货归属回执')}，归属已冻结，"
                    f"不能执行「{action}」；重复确认请直接使用「发起退货」，"
                    "如需冲销请由对账侧红冲回执后重办"
                )
            with store.edit(self.MODULE):
                return self._run_action(entry_id, action)

        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        # 幂等快路：已签发回执的单，归属已冻结；补报发运/改单均不得挪动，
        # 重复发起直接返回同一张回执，绝不重复记退
        frozen_no = entry.get("退货归属回执")
        if frozen_no:
            frozen = self.receipts.find_by_no(str(frozen_no))
            if frozen is not None:
                return entry, f"退货归属回执{frozen_no}已存在，重复确认返回同一张回执"

        error = self._validate_action(entry, action)
        if error:
            return None, error

        shipment = store.find_by_field(
            "shipment", "登记编号", str(entry.get("关联发运单") or ""))

        # 先在回执事务中签发（幂等），成功后再提交退货单状态；
        # 中断后重进：已签发的回执会被同单命中，退货单仍可凭既有回执继续确认
        receipt, issue_error = self.receipts.issue_receipt(entry, shipment)
        if issue_error:
            return None, issue_error

        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            # 签发前再次核对，防止两个事务之间归属被改动（仅针对尚未冻结的新单）
            latest_error = self._attribution_error(entry)
            if latest_error:
                return None, latest_error
            receipt_no = str(receipt["登记编号"])
            entry["退货归属回执"] = receipt_no
            entry["status"] = "已确认"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["处理结果"] = (
                f"实物按{entry.get('关联发运单')}原签收证明核验已交回，"
                f"归属回执{receipt_no}已签发（{receipt.get('status')}），"
                f"实际向{receipt.get('归属采购订单')}记退"
            )
            return entry, f"退货归属回执{receipt_no}已签发，退货单已确认"

    # ------------------------------------------------------------ 历史错账
    def list_mismatches(self) -> dict[str, Any]:
        """定位历史错挂组合：退货单填写订单与发运单账中归属不一致的全部记录。"""
        items: list[dict[str, Any]] = []
        for entry in store.rows(self.MODULE):
            shipment_no = entry.get("关联发运单")
            if not shipment_no:
                continue
            shipment = store.find_by_field("shipment", "登记编号", str(shipment_no))
            if shipment is None:
                continue
            owned_purchase = str(shipment.get("关联订单") or "")
            filled_purchase = str(entry.get("关联订单") or "")
            if filled_purchase != owned_purchase:
                items.append({
                    "退货单": entry.get("登记编号"),
                    "退货单id": entry.get("id"),
                    "关联发运单": shipment_no,
                    "填写采购订单": filled_purchase,
                    "发运实际归属采购订单": owned_purchase,
                    "仓储批次": shipment.get("关联仓储批次"),
                    "退货数量": entry.get("退货数量"),
                    "当前状态": entry.get("status"),
                    "已签发回执": entry.get("退货归属回执") or "",
                })
        return {
            "total": len(items),
            "items": items,
            "rule": "发运单账中关联订单为权威归属；同仓批不能替代订单关系",
        }

    def correct_attribution(
        self, entry_id: int, expected_purchase_no: str
    ) -> tuple[dict[str, Any] | None, str | None]:
        """修正历史错挂：只把归属改到发运单实际订单，并全程留痕。

        明确不做的事：不修改退货数量，不向任何采购订单写入金额或数量，
        已签发回执（实物已核验冻结）的退货单不允许在本流程挪动归属。
        """
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"退货单 {entry_id} 不存在或已归档"

            receipt_no = entry.get("退货归属回执")
            if receipt_no:
                return None, (
                    f"退货单已签发归属回执 {receipt_no}，归属已随实物核验冻结，"
                    "不能在修正流程挪动；如需冲销请走退货撤回后重办"
                )

            shipment_no = entry.get("关联发运单")
            shipment = store.find_by_field("shipment", "登记编号", str(shipment_no or ""))
            if shipment is None:
                return None, f"关联发运单 {shipment_no} 不存在，无法核对实际归属"

            owned_purchase = str(shipment.get("关联订单") or "")
            if str(expected_purchase_no) != owned_purchase:
                return None, (
                    f"修正目标 {expected_purchase_no} 仍不是发运单 {shipment_no} "
                    f"账中实际归属 {owned_purchase}，拒绝修正"
                )
            if store.find_by_field("purchase", "登记编号", owned_purchase) is None:
                return None, f"发运单实际归属采购订单 {owned_purchase} 不存在"

            original = entry.get("关联订单")
            if str(original) == owned_purchase:
                return entry, None  # 已是正确归属，幂等返回

            trail = entry.get("归属修正记录") or []
            trail.append({
                "原误挂采购订单": original,
                "修正为采购订单": owned_purchase,
                "依据": f"发运单{shipment_no}账中关联订单",
                "说明": "仅修正归属，未改动退货数量，未向任何采购订单写金额或数量",
            })
            entry["归属修正记录"] = trail
            entry["关联订单"] = owned_purchase
            entry["abnormal"] = False
            entry["处理结果"] = (
                f"串账已修正：原误挂{original}，按发运{shipment_no}实际归属改为{owned_purchase}"
            )
            return entry, None
