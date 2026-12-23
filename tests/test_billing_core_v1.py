import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from shared_lib.billing_core import calculate_day_billing


def test_v1_case_a_from_spec():
    # Ожидание до запуска (ТЗ разд. 4, тест A): [8, 7, 16] -> 1 + 1 + 2 = 4 блока; 360 руб.
    src = [8, 7, 16]
    res = calculate_day_billing(src, rule_version="V1")
    assert res.ok is True
    assert res.blocks == 4
    assert res.amount_rub == 360
    assert src == [8, 7, 16]  # Входной список не изменён


def test_v1_case_b_from_spec():
    # Ожидание до запуска (ТЗ разд. 4, тест B): [15, 30] -> 1 + 2 = 3 блока; 270 руб.
    res = calculate_day_billing([15, 30], rule_version="V1")
    assert res.ok is True
    assert res.blocks == 3
    assert res.amount_rub == 270


def test_v1_case_c_negative_rejected():
    # Ожидание до запуска (ТЗ разд. 4, тест C): [15, -1] -> отказ: отрицательное время
    res = calculate_day_billing([15, -1], rule_version="V1")
    assert res.ok is False
    assert res.error_code == "NEGATIVE_DURATION"
    assert "отрицательное время" in res.error_message.lower()


def test_v1_boundary_zero_session_adds_no_block():
    # Граничная проверка (вопрос по варианту): добавление 0 мин не создаёт новый блок
    base = calculate_day_billing([15], rule_version="V1")
    with_zero = calculate_day_billing([15, 0], rule_version="V1")
    assert base.blocks == 1 and base.amount_rub == 90
    assert with_zero.ok is True
    assert with_zero.blocks == 1
    assert with_zero.amount_rub == 90
    assert with_zero.total_minutes == 15


def test_v1_boundary_15_vs_16_minutes():
    # Граничная проверка стыка 15 мин (1 блок) и 16 мин (2 блока)
    res_15 = calculate_day_billing([15], rule_version="V1")
    res_16 = calculate_day_billing([16], rule_version="V1")
    assert res_15.blocks == 1 and res_15.amount_rub == 90
    assert res_16.blocks == 2 and res_16.amount_rub == 180


def test_v1_empty_list_rejected():
    # Граничная проверка: пустой список запрещён (Ф-04: "Непустой список длительностей")
    res = calculate_day_billing([], rule_version="V1")
    assert res.ok is False
    assert res.error_code == "EMPTY_DURATIONS"
