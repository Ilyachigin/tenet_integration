from pydantic import BaseModel
from typing import Optional, Dict, Any, Union


class StatusParams(BaseModel):
    gateway_token: str


class SettingsInfo(BaseModel):
    service_id: str
    merchant_id: str
    username: str
    password: str
    sign_key: str
    sandbox: bool = False


class GatewayStatusSchema(BaseModel):
    settings: SettingsInfo
    payment: StatusParams
    method_name: str


