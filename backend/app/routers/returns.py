"""退货串账修复与退货归属回执对账接口。

- GET  /api/returns/mismatches            定位历史错挂组合（含原误挂单号）
- POST /api/returns/orders/{id}/correct   按发运实际归属修正，仅改归属并留痕
- GET  /api/returns/receipts              未消费的有效回执（中断重进仍可见）
- GET  /api/returns/purchase/{id}/receipts 从采购订单查回归属本单的回执
- POST /api/returns/receipts/consume      采购侧凭回执记退（串账拦截、幂等）
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.return_order import ReturnOrderService
from app.services.return_receipt import STATUS_POSTED
from app.store import store

router = APIRouter(prefix="/api/returns", tags=["退货对账"])


class CorrectPayload(BaseModel):
    expected_purchase_no: str = Field(..., description="修正目标采购订单号，必须等于发运单账中归属")


class ConsumePayload(BaseModel):
    receipt_no: str
    purchase_no: str
    operator: str = "采购对账人"


@router.get("/mismatches")
def list_mismatches() -> dict[str, Any]:
    """诊断：返回全部退货单与发运单实际采购归属不一致的错挂组合。"""
    return ReturnOrderService().list_mismatches()


@router.post("/orders/{entry_id}/correct")
def correct_attribution(entry_id: int, payload: CorrectPayload) -> dict[str, Any]:
    """修正历史错挂：只修正归属并留痕，不写数量/金额。"""
    service = ReturnOrderService()
    entry, error = service.correct_attribution(entry_id, payload.expected_purchase_no.strip())
    if error:
        return {"ok": False, "message": error}
    return {"ok": True, "message": "退货归属已按发运实际订单修正，全程留痕", "entry": entry}


@router.get("/receipts")
def list_receipts(consumed: bool | None = None, purchase_no: str | None = None) -> dict[str, Any]:
    """回执查询：默认返回未消费的有效回执，可按订单过滤。"""
    rows = store.rows("return_receipt")
    if consumed is False:
        rows = [row for row in rows if row.get("status") != STATUS_POSTED]
    elif consumed is True:
        rows = [row for row in rows if row.get("status") == STATUS_POSTED]
    if purchase_no:
        rows = [
            row for row in rows
            if str(row.get("归属采购订单") or "") == str(purchase_no).strip()
        ]
    return {"total": len(rows), "items": rows}


@router.get("/purchase/{entry_id}/receipts")
def receipts_for_purchase(entry_id: int) -> dict[str, Any]:
    """独立对账人从采购订单接收/查回的有效回执（含已实收待入账的箱）。"""
    from app.services.purchase import PurchaseService

    return PurchaseService().return_receipts(entry_id)


@router.post("/receipts/consume")
def consume_receipt(payload: ConsumePayload) -> dict[str, Any]:
    """采购订单使用退货归属回执确认实退；归属不符直接拦截，重复确认幂等。"""
    from app.services.return_receipt import ReturnReceiptService

    receipt, error, repeated = ReturnReceiptService().consume_receipt(
        payload.receipt_no.strip(),
        payload.purchase_no.strip(),
        (payload.operator or "采购对账人").strip(),
    )
    if error:
        return {"ok": False, "message": error}
    message = (
        "该回执已入账，重复确认返回同一张回执，未重复记退"
        if repeated
        else "回执已按归属订单记退入账"
    )
    return {"ok": True, "message": message, "entry": receipt, "repeated": repeated}
