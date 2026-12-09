from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class SalesByProductRow:
    product_id: str
    product_name: str
    base_quantity: Decimal
    amount: Decimal


@dataclass(frozen=True)
class SalesByProductReport:
    period_from: date
    period_to: date
    rows: tuple[SalesByProductRow, ...]

    @property
    def total_amount(self) -> Decimal:
        return sum((row.amount for row in self.rows), Decimal(0))
