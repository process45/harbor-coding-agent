import pytest

from inventory import apply_discount, average_price, low_stock, total_quantity

ITEMS = [
    {"name": "towel", "quantity": 4, "price": 10.0},
    {"name": "soap", "quantity": 12, "price": 2.0},
    {"name": "robe", "quantity": 1, "price": 30.0},
]


def test_total_quantity_counts_every_item():
    assert total_quantity(ITEMS) == 17


def test_average_price():
    assert average_price(ITEMS) == pytest.approx(14.0)


def test_average_price_empty():
    assert average_price([]) == 0.0


def test_low_stock_lists_items_at_or_below_threshold():
    assert low_stock(ITEMS, 4) == ["towel", "robe"]


def test_apply_discount():
    assert apply_discount(50.0, 20) == 40.0


def test_apply_discount_rejects_bad_percent():
    with pytest.raises(ValueError):
        apply_discount(50.0, 120)
