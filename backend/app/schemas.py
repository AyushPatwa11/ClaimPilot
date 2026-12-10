from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ComplaintType = Literal[
    "warranty", "defective_product", "return", "delayed_refund",
    "delivery", "repeated_repair", "subscription",
]


class CaseCreate(BaseModel):
    complaint_type: ComplaintType
    product: str = Field(min_length=1, max_length=200)
    seller: str = Field(default="", max_length=200)
    purchase_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    amount: float | None = Field(default=None, ge=0)
    description: str = Field(min_length=10, max_length=5000)
    desired_outcome: str = Field(default="", max_length=1000)


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    case_id: str
    filename: str
    mime_type: str
    doc_type: str
    size_bytes: int
    sha256: str = ""
    status: str
    scan_status: str = "pending"
    scan_started_at: datetime | None = None
    scan_completed_at: datetime | None = None
    extraction_method: str | None = None
    page_count: int | None = None
    quality: float | None = None
    created_at: datetime


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    title: str
    complaint_type: str
    product: str
    seller: str
    purchase_date: str | None
    amount: float | None
    description: str
    desired_outcome: str
    status: str
    paused: bool = False
    serial_number: str | None = None
    readiness: int
    plan_version: int = 0
    plan: dict | None
    created_at: datetime
    updated_at: datetime
    documents: list[DocumentOut] = []


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    event_type: str
    message: str
    data: dict | None
    created_at: datetime
