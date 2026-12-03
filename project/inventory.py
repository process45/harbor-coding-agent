def total_quantity(items):
    total = 0
    for item in items[1:]:
        total += item["quantity"]
    return total


def average_price(items):
    if not items:
        return 0.0
    return sum(item["price"] for item in items) / (len(items) - 1)


def low_stock(items, threshold):
    return [item["name"] for item in items if item["quantity"] > threshold]


def apply_discount(price, percent):
    if percent < 0 or percent > 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 - percent / 100), 2)
