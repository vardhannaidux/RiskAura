"""Pydantic models mirroring schemas/avro/*.avsc (field names and enums must match exactly)."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PayeeType(str, Enum):
    PERSON = "PERSON"
    MERCHANT = "MERCHANT"


class TxnType(str, Enum):
    P2P = "P2P"
    P2M = "P2M"
    COLLECT = "COLLECT"
    QR = "QR"
    REFUND = "REFUND"


class Channel(str, Enum):
    APP = "APP"
    QR = "QR"
    COLLECT_REQUEST = "COLLECT_REQUEST"
    INTENT = "INTENT"


class DecisionType(str, Enum):
    APPROVE = "APPROVE"
    REVIEW = "REVIEW"
    DECLINE = "DECLINE"


class AlertKind(str, Enum):
    TXN_DECLINED = "TXN_DECLINED"
    TXN_REVIEW = "TXN_REVIEW"
    MULE_RING = "MULE_RING"
    DRIFT = "DRIFT"
    SYSTEM = "SYSTEM"


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


_ID = r"^[A-Za-z0-9_.:-]{1,64}$"
_VPA = r"^[A-Za-z0-9._-]{1,64}@[A-Za-z][A-Za-z0-9.-]{1,32}$"


class Transaction(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    txn_id: str = Field(pattern=_ID)
    event_time: int = Field(ge=1_500_000_000_000, description="epoch milliseconds")
    payer_id: str = Field(pattern=_ID)
    payer_vpa: str = Field(pattern=_VPA)
    payee_id: str = Field(pattern=_ID)
    payee_vpa: str = Field(pattern=_VPA)
    payee_type: PayeeType
    amount: float = Field(gt=0, le=10_000_000)
    txn_type: TxnType
    channel: Channel
    device_id: str = Field(min_length=1, max_length=64)
    ip_address: str | None = None
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    city: str | None = None
    merchant_category: str | None = None
    sim_changed_recently: bool = False
    pin_attempts: int = Field(default=1, ge=0, le=10)
    label_is_fraud: bool | None = None
    label_scenario: str | None = None

    @field_validator("payee_id")
    @classmethod
    def _not_self(cls, v: str, info):
        if info.data.get("payer_id") == v:
            raise ValueError("payer and payee must differ")
        return v

    def scoring_view(self) -> dict:
        """Payload without ground-truth labels: what scoring is allowed to see."""
        return self.model_dump(exclude={"label_is_fraud", "label_scenario"})


class Decision(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    txn_id: str
    payer_id: str
    decided_at: int
    decision: DecisionType
    risk_score: float = Field(ge=0, le=1)
    layer_scores: dict[str, float]
    reason_codes: list[str]
    rules_fired: list[str] = []
    model_version: str
    challenger_score: float | None = None
    degraded: bool = False
    latency_ms: float


class AnalystLabel(BaseModel):
    txn_id: str
    case_id: str
    analyst_id: str
    labelled_at: int
    is_fraud: bool
    fraud_type: str | None = None
    notes: str | None = None


class Alert(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    alert_id: str
    created_at: int
    kind: AlertKind
    severity: Severity
    subject_ids: list[str]
    summary: str
    reason_codes: list[str] = []
