from datetime import datetime, timezone, timedelta

from fastapi import Response, Request

import config
from client.http import send_request
from schemas.payment import PaymentRequestSchema
from schemas.callback import GatewayCallbackSchema
from schemas.status import GatewayStatusSchema
from utils.logger import logger
from gateway.builder import (
    db,
    GatewayRequestContext,
    gateway_body,
    gateway_callback_body,
    headers_param,
    response_handler,
    callback_jwt,
    gateway_auth_body,
    gateway_auth_response,
    base_url,
    gateway_status_body,
    verify_gateway_callback,
    gateway_method_body,
    is_declined
)


async def handle_pay(data: PaymentRequestSchema):
    raw_data = data.model_dump(mode="json", exclude_none=True)
    logger.info(f"Business request body: {raw_data}")

    contexts: list[GatewayRequestContext] = []

    settings = raw_data.get("settings", {})

    auth_token = db.get_auth_token(settings.get("merchant_id"))
    if auth_token is None:
        contexts, auth_token = _request_auth_token(settings, contexts)

    gateway_domain = base_url(settings.get("sandbox"))
    headers = headers_param(settings, auth_token)

    # Invoice create
    gateway_payload, redirect_data = gateway_body(raw_data)
    url = f"{gateway_domain}/v1/api/invoice/create"
    response = send_request('POST', url, headers, gateway_payload)

    contexts.append(
        GatewayRequestContext(
            request_type="pay",
            request_url=url,
            request_data=gateway_payload,
            response_data=response,
            duration=response["duration"],
            redirect_data=redirect_data,
            merchant_token=raw_data.get("payment", {}).get("merchant_private_key"),
            callback_password=settings.get("password", "")
        )
    )

    gateway_response = response.get("response", {})
    if not is_declined(gateway_response):

        # Method select
        gateway_payload, invoice = gateway_method_body(response)
        url = f"{gateway_domain}/v1/api/payment/method/select/{invoice}"
        response = send_request('POST', url, headers, gateway_payload)

        contexts.append(
            GatewayRequestContext(
                request_type="requisite",
                request_url=url,
                request_data=gateway_payload,
                response_data=response,
                redirect_data=redirect_data,
                duration=response["duration"]
            )
        )

    return response_handler(contexts)


async def handle_status(data: GatewayStatusSchema):
    raw_data = data.model_dump(mode="json", exclude_none=True)
    logger.info(f"Business request body: {raw_data}")

    contexts: list[GatewayRequestContext] = []

    settings = raw_data.get("settings", {})

    auth_token = db.get_auth_token(settings.get("merchant_id"))
    if auth_token is None:
        contexts, auth_token = _request_auth_token(settings, contexts)

    invoice_id = gateway_status_body(raw_data)
    gateway_domain = base_url(settings.get("sandbox"))

    url = f"{gateway_domain}/v1/api/invoice/status/{invoice_id}"
    headers = headers_param(settings=settings, auth_token=auth_token)

    response = send_request('GET', url, headers, "")

    contexts.append(
        GatewayRequestContext(
            request_type="status",
            request_url=url,
            request_data={
                "invoice_id": invoice_id
            },
            response_data=response,
            duration=response["duration"]
        )
    )

    return response_handler(contexts)


async def handle_callback(data: GatewayCallbackSchema, raw_body: bytes, request: Request):
    raw_data = data.model_dump(exclude_none=True)
    logger.info(f"Gateway callback body: {raw_data}")

    merchant_token, password = db.get_token(raw_data.get("invoice"))
    gateway_signature = request.headers.get("X-Signature")

    if password is None or merchant_token is None:
        logger.info("Transaction token not found")
        return Response(content="ok", status_code=404)

    if verify_gateway_callback(raw_body, gateway_signature, password):
        gateway_token, callback_body = gateway_callback_body(raw_data)
        jwt_token = callback_jwt(callback_body, merchant_token)
        headers = headers_param(bearer_token=jwt_token)

        url = f"{config.TENET_BUSINESS_URL}/callbacks/v2/gateway_callbacks/{gateway_token}"

        send_request('POST', url, headers, callback_body)
        return Response(content="ok", status_code=200)
    else:
        logger.info(f"Wrong signature: {gateway_signature}")

        return Response(content="ok", status_code=400)


def _request_auth_token(settings: dict, contexts: list[GatewayRequestContext]):
    auth_token = db.get_auth_token(settings.get("merchant_id"))

    if not auth_token:
        auth_context = _handle_auth_token(settings)
        contexts.append(auth_context)
        auth_response = auth_context.response_data.get("response", {})
        auth_token = auth_response.get("result", {}).get("access_token")

    return contexts, auth_token


def _handle_auth_token(settings: dict) -> GatewayRequestContext:
    gateway_payload = gateway_auth_body(settings)

    gateway_domain = base_url(settings.get("sandbox"))
    url = f"{gateway_domain}/v1/api/auth"
    headers = headers_param(settings)

    response = send_request('POST', url, headers, gateway_payload)

    auth_data = gateway_auth_response(response)
    if auth_data:
        auth_token = auth_data.get("access_token")
        gateway_expires = int(auth_data.get("expires_in", 0))

        expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(gateway_expires - 300, 0))
        db.upsert_auth_token(settings.get("merchant_id"), auth_token, expires_at)

    context = GatewayRequestContext(
        request_type="auth",
        request_url=url,
        request_data=gateway_payload,
        response_data=response,
        duration=response["duration"],
    )

    return context

