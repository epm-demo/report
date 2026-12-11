from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class OrderLine:
    product_id: str
    unit_name: str | None
    coefficient: Decimal
    quantity: Decimal
    unit_price: Decimal
