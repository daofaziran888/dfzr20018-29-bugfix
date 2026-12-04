"""采购订单领域服务：校验仓储批次存在才允许下达订单，退货影响订单状态。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PurchaseService(BaseModuleService):
    MODULE = "purchase"
    ENTITY = "订单"
    OPERATION_TERM = "下达订单"
    LIST_FIELDS = ["采购商", "药材品种", "订购数量", "交货日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["采购商", "药材品种", "订购数量"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"下达订单": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        warehouse_id = values.get("关联仓储批次")
        if warehouse_id:
            wh = store.find_by_field("warehouse", "登记编号", warehouse_id)
            if wh is None:
                errors.append(f"仓储批次 {warehouse_id} 不存在")
            elif wh.get("status") != "已确认":
                errors.append(f"仓储批次 {warehouse_id} 状态为 {wh.get('status')}，需先确认入库")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action in ("下达订单", "提交确认"):
            warehouse_id = entry.get("关联仓储批次")
            if warehouse_id:
                wh = store.find_by_field("warehouse", "登记编号", warehouse_id)
                if wh and wh.get("status") != "已确认":
                    return f"仓储批次 {warehouse_id} 未确认，无法{action}"
        return None

    def return_receipts(self, entry_id: int) -> dict[str, Any]:
        """采购确认页面用退货归属回执核对实际该向本订单记退的箱。

        只返回回执载明「归属采购订单」为本订单的回执；别的订单（即使同仓批）
        的回执不会出现，从数据可见性上杜绝串账。
        """
        from app.services.return_receipt import STATUS_PENDING

        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"error": f"订单 {entry_id} 不存在或已归档"}
        purchase_no = str(entry.get("登记编号") or "")
        receipts = [
            row for row in store.rows("return_receipt")
            if str(row.get("归属采购订单") or "") == purchase_no
        ]
        return {
            "purchase": purchase_no,
            "purchase_id": entry_id,
            "rule": "只按退货归属回执载明的本订单归属记退；同仓批不替代订单关系",
            "total": len(receipts),
            "pending_count": sum(1 for r in receipts if r.get("status") == STATUS_PENDING),
            "items": receipts,
        }