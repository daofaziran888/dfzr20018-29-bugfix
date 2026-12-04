"""退货归属回执领域服务。

回执是退货归属的权威凭证：退货经办人按发运单的原签收证明核验实物已交回后才签发，
签发瞬间冻结「发运单 -> 账中采购订单」的归属关系。

领域规则：
1. 一张退货单只能有一张回执，重复发起退货返回同一张（幂等），不重复记退；
2. 回执只记录实际交回的箱数/数量，归属以发运单账中订单为准，同仓批不能替代订单关系；
3. 采购侧（独立对账人）只能按回执载明的归属订单消费：向别的订单记退一律拦截；
4. 原发运补报、改单都不能改动已签发回执的归属，待入账回执不会被挪到别的采购单；
5. 回执不允许手工登记，只能由退货单「发起退货」流程核验后签发。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 回执状态：签发即待入账（实物已收、等待采购侧记退），消费后已入账
STATUS_PENDING = "待入账"
STATUS_POSTED = "已入账"


class ReturnReceiptService(BaseModuleService):
    MODULE = "return_receipt"
    ENTITY = "退货归属回执"
    OPERATION_TERM = "签发回执"
    LIST_FIELDS = [
        "回执编号", "实退箱数", "实退数量", "签发日期", "签收证明编号",
        "归属发运单", "归属采购订单", "入账订单", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["回执编号", "归属发运单", "归属采购订单"]
    STATUS_ORDER = [STATUS_PENDING, STATUS_POSTED]
    ACTION_RULES = {"回执入账": STATUS_POSTED}
    NEGATIVE_ACTIONS: list[str] = []
    ACTION_HOLD = None
    # 回执一经实物核验签发即为有效凭证；待入账（已实收待记退）与已入账都可被退货单引用
    CONFIRMED_STATUSES = [STATUS_PENDING, STATUS_POSTED]

    # 回执是核验后签发的凭证，不允许通过通用登记入口手工创建，避免绕过实物核验
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        return None, [
            "退货归属回执不允许手工登记，请在退货处理中对实物交回的退货单执行「发起退货」，"
            "系统核验原签收证明后统一签发",
        ]

    # ------------------------------------------------------------------ 签发
    def issue_receipt(
        self,
        return_entry: dict[str, Any],
        shipment: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str | None]:
        """核验实物交回后为退货单签发归属回执；同单重复发起返回既有回执。

        调用方（退货单服务）必须先完成发运单归属与退货单填写订单的核对，
        本方法只负责按权威归属冻结凭证并保证幂等。
        """
        return_no = str(return_entry.get("登记编号") or "")
        if not return_no:
            return None, "退货单缺少登记编号，无法签发归属回执（登记编号是跨单核对的连接键）"
        existing = self.find_by_return(return_no)
        if existing is not None:
            # 重复确认返回同一张回执，绝不重复记退
            return existing, None

        shipment_no = str(shipment.get("登记编号") or "")
        owned_purchase = str(shipment.get("关联订单") or "")

        boxes = self._actual_boxes(return_entry)
        quantity = self._actual_quantity(return_entry)
        if quantity <= 0:
            return None, "退货数量必须大于 0：只有实际交回的箱才记退，零数量不签发回执"

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            receipt_no = self._next_receipt_no(rows)
            sign_proof = f"SIGN-{shipment_no}"
            receipt = {
                "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
                "登记编号": receipt_no,
                "回执编号": receipt_no,
                "实退箱数": boxes,
                "实退数量": quantity,
                "签发日期": date.today().isoformat(),
                "签收证明编号": sign_proof,
                "负责人": return_entry.get("负责人") or "售后经办人",
                "生效版本": "V1.0",
                "备注说明": (
                    f"按{shipment_no}原签收证明核验实物已交回；归属冻结为采购订单{owned_purchase}，"
                    "原发运补报或改单均不得挪动本回执"
                ),
                "关联退货单": return_no,
                "归属发运单": shipment_no,
                "归属采购订单": owned_purchase,
                "入账订单": "",
                "入账日期": "",
                "入账经办人": "",
                "status": STATUS_PENDING,
                "pending": True,
                "abnormal": False,
            }
            rows.append(receipt)
        return receipt, None

    # ------------------------------------------------------------------ 消费
    def consume_receipt(
        self,
        receipt_no: str,
        purchase_no: str,
        operator: str = "采购对账人",
    ) -> tuple[dict[str, Any] | None, str | None, bool]:
        """采购侧按归属回执记退（消费回执）。

        串账拦截：purchase_no 必须与回执冻结的归属采购订单一致，
        任何同仓批的另一张订单都不能消费这张回执。
        返回值第三项为是否命中「已入账」的重复确认（幂等，不重复记退）。
        """
        with store.edit(self.MODULE):
            receipt = store.find_by_field(self.MODULE, "登记编号", str(receipt_no))
            if receipt is None:
                return None, f"退货归属回执 {receipt_no} 不存在，无法记退", False

            owned = str(receipt.get("归属采购订单") or "")
            if str(purchase_no) != owned:
                return None, (
                    f"串账拦截：回执 {receipt_no} 载明的归属采购订单是 {owned}，"
                    f"不能向 {purchase_no} 记退；同仓批不能替代订单关系"
                ), False

            # 幂等：重复确认返回同一张回执，不重复记退
            if receipt.get("status") == STATUS_POSTED:
                return receipt, None, True

            receipt["status"] = STATUS_POSTED
            receipt["pending"] = False
            receipt["入账订单"] = owned
            receipt["入账日期"] = date.today().isoformat()
            receipt["入账经办人"] = operator
            receipt["备注说明"] = (
                f"{receipt.get('备注说明', '')}；已由{operator}按归属订单{owned}消费记退"
            )
            return receipt, None, False

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.ENTITY}可执行范围"
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        # 通用动作按回执自身冻结的归属订单入账；想记到别的订单会被消费校验拦截
        receipt, error, _repeated = self.consume_receipt(
            str(entry.get("登记编号") or ""),
            str(entry.get("归属采购订单") or ""),
        )
        if error:
            return None, error
        return receipt, f"{self.ENTITY}已按归属订单{receipt.get('归属采购订单')}入账"

    # ------------------------------------------------------------------ 查询
    def find_by_return(self, return_no: str) -> dict[str, Any] | None:
        return store.find_by_field(self.MODULE, "关联退货单", str(return_no))

    def find_by_no(self, receipt_no: str) -> dict[str, Any] | None:
        return store.find_by_field(self.MODULE, "登记编号", str(receipt_no))

    def receipts_for_purchase(self, purchase_no: str) -> list[dict[str, Any]]:
        """独立对账人从订单接收/查回的回执：归属该订单的全部回执（含未消费）。"""
        return [
            row for row in store.rows(self.MODULE)
            if str(row.get("归属采购订单") or "") == str(purchase_no)
        ]

    def unconsumed_receipts(self) -> list[dict[str, Any]]:
        """未消费的有效回执：中断后重进仍能发现这些已实收待入账的箱。"""
        return [row for row in store.rows(self.MODULE) if row.get("status") == STATUS_PENDING]

    # ------------------------------------------------------------------ 工具
    @staticmethod
    def _next_receipt_no(rows: list[dict[str, Any]]) -> str:
        year = date.today().year
        seq = 1
        existing = {str(row.get("回执编号") or "") for row in rows}
        while f"RAR-{year}-{seq:03d}" in existing:
            seq += 1
        return f"RAR-{year}-{seq:03d}"

    @staticmethod
    def _actual_boxes(return_entry: dict[str, Any]) -> int:
        # 一箱为一个交回单位；未单独填报箱数时，按实际退货数量对应的整箱计 1 箱
        raw = return_entry.get("实退箱数")
        try:
            boxes = int(raw)
            if boxes > 0:
                return boxes
        except (TypeError, ValueError):
            pass
        return 1

    @staticmethod
    def _actual_quantity(return_entry: dict[str, Any]) -> int:
        try:
            return int(float(return_entry.get("退货数量") or 0))
        except (TypeError, ValueError):
            return 0
