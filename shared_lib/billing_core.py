from dataclasses import dataclass, field
import math
import os
from typing import Sequence

BLOCK_MINUTES = 15
BLOCK_PRICE_RUB = 90

@dataclass(frozen=True)
class BillingResult:
    ok: bool
    rule_version: str
    durations: list[int]
    total_minutes: int
    blocks: int
    amount_rub: int
    detail_summary: str = ""
    diag_trace: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None

def is_diag_enabled() -> bool:
    return os.getenv("DEBUG_DIAG", "0") == "1"

def calculate_day_billing(durations: Sequence[int], rule_version: str = "V2") -> BillingResult:
    items = list(durations)
    diag: list[str] = []
    if is_diag_enabled():
        diag.append(f"[DIAG] Вход: durations={items}, rule_version={rule_version}")

    if not items:
        return BillingResult(
            ok=False, rule_version=rule_version, durations=[],
            total_minutes=0, blocks=0, amount_rub=0, diag_trace=diag,
            error_code="EMPTY_DURATIONS",
            error_message="Список длительностей консультаций не может быть пустым",
        )

    for idx, mins in enumerate(items, start=1):
        if not isinstance(mins, int) or isinstance(mins, bool):
            return BillingResult(
                ok=False, rule_version=rule_version, durations=items,
                total_minutes=0, blocks=0, amount_rub=0, diag_trace=diag,
                error_code="INVALID_TYPE",
                error_message=f"Позиция #{idx}: длительность должна быть целым числом минут",
            )
        if mins < 0:
            return BillingResult(
                ok=False, rule_version=rule_version, durations=items,
                total_minutes=0, blocks=0, amount_rub=0, diag_trace=diag,
                error_code="NEGATIVE_DURATION",
                error_message=f"Позиция #{idx}: отрицательное время ({mins} мин) запрещено",
            )

    total_minutes = sum(items)
    if rule_version == "V1":
        per_session_blocks = [0 if m == 0 else math.ceil(m / BLOCK_MINUTES) for m in items]
        blocks = sum(per_session_blocks)
        detail = ", ".join(f"{m} мин ({b} бл.)" for m, b in zip(items, per_session_blocks))
    elif rule_version == "V2":
        blocks = 0 if total_minutes == 0 else math.ceil(total_minutes / BLOCK_MINUTES)
        detail = ", ".join(f"{m} мин" for m in items) + f" -> сумма {total_minutes} мин ({blocks} бл.)"
    else:
        return BillingResult(
            ok=False, rule_version=rule_version, durations=items,
            total_minutes=total_minutes, blocks=0, amount_rub=0, diag_trace=diag,
            error_code="UNKNOWN_RULE",
            error_message=f"Неизвестная версия правила расчёта: {rule_version}",
        )

    amount_rub = blocks * BLOCK_PRICE_RUB
    if is_diag_enabled():
        diag.append(f"[DIAG] Итог: total_minutes={total_minutes}, blocks={blocks}, amount_rub={amount_rub}")

    return BillingResult(
        ok=True,
        rule_version=rule_version,
        durations=items,
        total_minutes=total_minutes,
        blocks=blocks,
        amount_rub=amount_rub,
        detail_summary=detail,
        diag_trace=diag,
    )
