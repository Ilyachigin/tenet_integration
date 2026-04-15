from pydantic import BaseModel, ConfigDict


class CallbackSettings(BaseModel):
    model_config = ConfigDict(extra="allow")


class MerchantDataSchema(CallbackSettings):
    email: str | None = None


class ProviderSchema(CallbackSettings):
    method: str | None = None
    stage: str | None = None
    transaction_id: str | None = None
    currency: str | None = None
    amount: int | float | None = None
    amount_exp: int | None = None
    exchange_rate: str | float | None = None


class SettlementSchema(CallbackSettings):
    commission: int | float | None = None
    currency: str | None = None
    amount_exp: int | None = None
    amount: int | float | None = None


class GatewayCallbackSchema(CallbackSettings):
    order_id: str | None = None
    invoice: str | None = None
    status: str | None = None
    amount: int | float | None = None
    currency: str | None = None
    language: str | None = None
    account: str | None = None
    service: int | None = None
    cheque_url: str | None = None
    paid_at: int | None = None
    transaction_id: str | None = None

    merchant_data: MerchantDataSchema
    provider: ProviderSchema
    settlement: SettlementSchema

