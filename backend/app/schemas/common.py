"""Shared Pydantic v2 schema types, camelCase serializer config, and validators."""

import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _validate_email(value: str) -> str:
    cleaned = value.strip().lower()
    if len(cleaned) > 320 or not _EMAIL_RE.match(cleaned):
        raise ValueError("Invalid email address format.")
    return cleaned


ValidatedEmail = Annotated[str, AfterValidator(_validate_email)]

TransactionCategory = Literal[
    "Food & Dining",
    "Shopping",
    "Education & Books",
    "Housing & Rent",
    "Entertainment",
    "Transport",
    "Utilities",
    "Freelance / Income",
    "Investments",
    "Health & Fitness",
]

AccountCategory = Literal["bank", "upi", "savings", "cash"]
AccountDisplayName = Literal["HDFC Bank", "UPI / GPay", "ICICI Savings", "Cash / Pocket"]
TransactionType = Literal["income", "expense"]
TransactionStatus = Literal["completed", "pending", "flagged"]

ActionPlanStatus = Literal["active", "completed", "in_progress"]
ActionStepStatus = Literal["pending", "approved", "executed", "dismissed"]
ActionType = Literal[
    "freeze_subscription",
    "set_budget_cap",
    "auto_transfer",
    "negotiate_bill",
    "swap_expense",
]
ImpactBadge = Literal["High", "Medium", "Quick Win"]
AlertType = Literal["warning", "alert", "tip", "info"]
ChatSender = Literal["user", "copilot"]
UserRole = Literal["user", "admin"]

PositiveMoney = Annotated[
    Decimal,
    Field(gt=Decimal("0"), max_digits=14, decimal_places=2, allow_inf_nan=False),
]
NonNegativeMoney = Annotated[
    Decimal,
    Field(ge=Decimal("0"), max_digits=14, decimal_places=2, allow_inf_nan=False),
]


def to_camel(field_name: str) -> str:
    """Convert snake_case field names to camelCase aliases."""
    parts = field_name.split("_")
    return parts[0] + "".join(word.capitalize() for word in parts[1:])


class BaseSchema(BaseModel):
    """Base schema supporting ORM attribute loading and camelCase/snake_case population."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=True,
    )


class CamelSchema(BaseSchema):
    """Schema emitting camelCase JSON keys compatible with frontend TypeScript models."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
    )
