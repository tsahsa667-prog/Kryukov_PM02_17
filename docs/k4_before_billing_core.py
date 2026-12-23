from dataclasses import dataclass
from typing import Sequence

BLOCK_MINUTES = 15
BLOCK_PRICE_RUB = 90


@dataclass(frozen=True)
class BillingResult:
    ok: bool
    rule_version: str
    durations: tuple[int, ...]
    total_minutes: int
    blocks: int
    amount_rub: int
    error_code: str = ""
    error_message: str = ""


def calculate_day_billing(
    durations: Sequence[int],
    rule_version: str = "V1",
) -> BillingResult:
    """
    Чистое расчётное ядро Ф-04 (V1) и Ф-05 (V2).
    Не открывает окна, не обращается к БД, не изменяет переданную коллекцию.
    """
    if rule_version not in ("V1", "V2"):
        return BillingResult(
            ok=False,
            rule_version=rule_version,
            durations=(),
            total_minutes=0,
            blocks=0,
            amount_rub=0,
            error_code="INVALID_RULE_VERSION",
            error_message=f"Неизвестная версия правила расчёта: {rule_version}",
        )

    if durations is None or len(durations) == 0:
        return BillingResult(
            ok=False,
            rule_version=rule_version,
            durations=(),
            total_minutes=0,
            blocks=0,
            amount_rub=0,
            error_code="EMPTY_DURATIONS",
            error_message="Отказ: список длительностей консультаций не может быть пустым",
        )

    clean_items: list[int] = []
    for raw in durations:
        if isinstance(raw, bool) or not isinstance(raw, int):
            return BillingResult(
                ok=False,
                rule_version=rule_version,
                durations=(),
                total_minutes=0,
                blocks=0,
                amount_rub=0,
                error_code="INVALID_TYPE",
                error_message="Отказ: длительность должна быть целым числом минут",
            )
        if raw < 0:
            return BillingResult(
                ok=False,
                rule_version=rule_version,
                durations=(),
                total_minutes=0,
                blocks=0,
                amount_rub=0,
                error_code="NEGATIVE_DURATION",
                error_message="Отказ: отрицательное время",
            )
        clean_items.append(raw)

    total_minutes = sum(clean_items)

    if rule_version == "V1":
        # Ф-04: каждый сеанс округляется вверх по 15 мин отдельно; 0 мин -> 0 блоков
        blocks = sum(0 if m == 0 else (m + BLOCK_MINUTES - 1) // BLOCK_MINUTES for m in clean_items)
    else:
        # Ф-05 (V2): суммируем все минуты за день и округляем вверх один раз
        blocks = 0 if total_minutes == 0 else (total_minutes + BLOCK_MINUTES - 1) // BLOCK_MINUTES

    amount_rub = blocks * BLOCK_PRICE_RUB

    return BillingResult(
        ok=True,
        rule_version=rule_version,
        durations=tuple(clean_items),
        total_minutes=total_minutes,
        blocks=blocks,
        amount_rub=amount_rub,
    )
