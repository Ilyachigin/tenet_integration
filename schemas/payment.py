from pydantic import BaseModel, HttpUrl
from typing import Optional


class CustomerParams(BaseModel):
    email: str


class InnerParams(BaseModel):
    customer: CustomerParams


class PaymentInfo(BaseModel):
    token: str
    gateway_amount: int
    gateway_currency: str
    merchant_private_key: str
    order_number: Optional[str] = None
    product: str


class SettingsInfo(BaseModel):
    service_id: str
    merchant_id: str
    username: str
    password: str
    sign_key: str
    sandbox: bool = False
    wrapped_to_json_response: bool = True


class PaymentRequestSchema(BaseModel):
    params: Optional[InnerParams]
    payment: PaymentInfo
    settings: SettingsInfo
    charge_page_url: Optional[HttpUrl]
    processing_url: Optional[HttpUrl]
    method_name: Optional[str]
