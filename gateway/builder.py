import hashlib
import hmac

import jwt
import base64
from typing import Dict, Any, Optional
from datetime import datetime
from dataclasses import dataclass

from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes

import config
from utils.db import DatabaseStorage


db = DatabaseStorage()

REQUISITE_METHOD = "sbp_aquiring"
GATEWAY_METHOD = "qrnspk-ru"


@dataclass
class GatewayRequestContext:
    request_type: str
    request_url: str
    request_data: Dict[str, Any]
    response_data: Dict[str, Any]
    duration: float
    redirect_data: Optional[Dict[str, Any]] = None
    merchant_token: str = None
    callback_password: str = None


def gateway_body(business_data: Dict) -> tuple[dict, dict]:
    params = business_data.get("params")

    main_dict = main_params(business_data)
    customer_dict = customer_params(params)

    body = {
        **main_dict,
        "merchant_data": customer_dict
    }

    redirect_data = {
        "method": REQUISITE_METHOD,
        "wrapped_to_json_response": business_data.get("settings", {}).get("wrapped_to_json_response"),
        "processing_url": business_data.get("processing_url"),
        "charge_page_url": business_data.get("charge_page_url")
    }

    return body, redirect_data

def gateway_method_body(response: Dict) -> tuple[dict[str, Any], Any]:
    gateway_response = response.get("response", {})

    response_result = gateway_response.get("result", {})
    invoice = response_result.get("invoice", "")

    body = {
        "name": GATEWAY_METHOD
    }

    return body, invoice


def gateway_status_body(business_data: Dict) -> str | None:
    payment = business_data.get("payment", {})

    transaction_id = payment.get("gateway_token")

    return transaction_id


def gateway_callback_body(data: dict) -> tuple:
    gateway_currency = data.get("currency")
    gateway_amount = data.get("amount")
    token = data.get("invoice")

    transaction_status = status_mapping(data)
    declination_reason = (
        data.get("details", {}).get("error", {}).get("message")
        if transaction_status == "declined"
        else transaction_status
    )

    contexts = [GatewayRequestContext(
            request_type="callback",
            request_url=f"{config.TENET_BUSINESS_URL}/callbacks/v2/gateway_callbacks/{token}",
            request_data=data,
            response_data={},
            duration=0.1
        )]

    callback_body = {
        "status": transaction_status,
        "reason": declination_reason,
        "currency": gateway_currency,
        "amount": gateway_amount,
        "logs": response_logs_params(contexts)
    }

    return token, callback_body


def gateway_pay_response(contexts: list[GatewayRequestContext]) -> Dict:
    main_context = find_request(contexts, "requisite")

    gateway_response = main_context.response_data.get("response", {})
    gateway_result = gateway_response.get("result", {})

    token = gateway_result.get("invoice")
    requisite_object = build_requisites(gateway_result, REQUISITE_METHOD)

    temp = {
        "result": "OK",
        "status": "pending",
        "gateway_token": token,
        "requisites": requisite_object,
        "redirect_request": response_redirect_params(main_context.redirect_data),
        "logs": response_logs_params(contexts)
    }
    print(temp)
    return temp


def gateway_status_response(contexts: list[GatewayRequestContext]) -> Dict:
    main_context = find_request(contexts)

    gateway_response = main_context.response_data.get("response", {})
    gateway_result = gateway_response.get("result", {})

    gateway_amount = gateway_result.get("amount")
    gateway_currency = gateway_result.get("currency")

    transaction_status = status_mapping(gateway_result)
    declination_reason = (
        gateway_result.get("details", {}).get("error", {}).get("message")
        if transaction_status == "declined"
        else transaction_status
    )

    return {
        "result": "OK",
        "status": transaction_status,
        "details": declination_reason,
        "amount": gateway_amount ,
        "currency": gateway_currency,
        "logs": response_logs_params(contexts)
    }


def gateway_declined_response(contexts: list[GatewayRequestContext]) -> Dict:
    #todo
    main_context = find_request(contexts)

    response_body = main_context.response_data.get("response", {})
    error_message = response_body.get("message", {})

    return {
        "result": False,
        "status": "declined",
        "details": error_message,
        "logs": response_logs_params(contexts)
    }


def response_handler(contexts: list[GatewayRequestContext]) -> dict | None:
    main_context = find_request(contexts)
    response = main_context.response_data

    if main_context.request_type == "status":
        return gateway_status_response(contexts)

    gateway_response = response.get("response", {})

    if is_declined(gateway_response):
        return gateway_declined_response(contexts)

    if response.get("status") == "ok":
        database_insert(gateway_response, main_context.merchant_token, password=main_context.callback_password)

        return gateway_pay_response(contexts)

    return gateway_declined_response(contexts)


def customer_params(data: dict) -> Dict:
    customer = data.get("customer")

    params = {
        "email": customer.get("email")
    }
    return clean_data(params)


def main_params(business_data: dict) -> Dict:
    payment_params = business_data.get("payment", {})
    settings_params = business_data.get("settings", {})

    params = {
        "order_id": payment_params.get("token"),
        "amount": payment_params.get("gateway_amount"),
        "service": int(settings_params.get("service_id")),
        "currency": payment_params.get("gateway_currency"),
        "language": "ru",
        "callback_url": f"{config.TENET_BASE_URL}/callback",
        "transaction_note": payment_params.get("order_number") or payment_params.get("product"),
        "error_url": business_data.get("processing_url"),
        "success_url": business_data.get("processing_url")

    }
    return clean_data(params)


def response_redirect_params(redirect_data: Dict[str, Any]) -> Dict:
    is_wrapped = redirect_data.get("wrapped_to_json_response")

    redirect_url = (
        redirect_data.get("processing_url")
        if is_wrapped
        else redirect_data.get("charge_page_url")
    )

    redirect_type = "get_with_processing" if is_wrapped else "post"

    return {
        "url": redirect_url,
        "type": redirect_type
    }


def response_logs_params(contexts: list[GatewayRequestContext]) -> list:
    logs_list = []

    for context in contexts:
        gateway_log = {
            "gateway": "Tenet",
            "request": {
                "url": context.request_url,
                "params": context.request_data
            },
            "status": context.request_data.get("status_code") or "200",
            "response": context.response_data,
            "kind": context.request_type,
            "created_at": datetime.now().isoformat(),
            "duration": context.duration
        }
        logs_list.append(gateway_log)

    return logs_list


def status_mapping(response: dict) -> str:
    transaction_status = response.get("status", "")

    if transaction_status == "4":
        return "approved"
    if transaction_status in {"-1", "-3", "-4"}:
        return "declined"

    return "pending"


def is_declined(response: dict) -> bool:
    result = response.get("result", {})

    return "declined" == status_mapping(result)


def callback_jwt(callback_body: dict, merchant_token: str) -> str:
    sign_key = config.TENET_SIGN_KEY
    secure_data = merchant_token_encrypt(merchant_token, sign_key)

    return jwt.encode(
        payload={**callback_body, "secure": secure_data},
        key=sign_key,
        algorithm="HS512"
    )


def merchant_token_encrypt(merchant_token: str, sign_key: str) -> dict:
    def pad(data: bytes) -> bytes:
        pad_len = 16 - (len(data) % 16)
        return data + bytes([pad_len] * pad_len)

    key = sign_key.encode('utf-8')[:32]
    iv = get_random_bytes(16)

    cipher = AES.new(key, AES.MODE_CBC, iv)
    padded_data = pad(merchant_token.encode('utf-8'))
    encrypted = cipher.encrypt(padded_data)

    return {
        "encrypted_data": base64.b64encode(encrypted).decode('utf-8'),
        "iv_value": base64.b64encode(iv).decode('utf-8')
    }


def headers_param(settings: dict = None, auth_token: str = None, bearer_token: str = None) -> dict:
    headers = {
        "Content-Type": "application/json"
    }

    if settings:
        headers["x-merchant-id"] = settings.get("merchant_id")

    if auth_token:
        headers['x-auth-token'] = auth_token

    if bearer_token:
        headers['Authorization'] = f'Bearer {bearer_token}'

    return headers


def gateway_auth_body(settings: dict) -> dict:
    return {
        "username": settings.get("username"),
        "password": settings.get("password")
    }


def gateway_auth_response(auth_data: dict) -> dict[Any, Any] | None:
    response = auth_data.get("response", {})

    if response.get("success"):
        return response.get("result", {})

    return None


def database_insert(data, bearer_token, password):
    result = data.get("result", {})
    token = result.get("invoice")

    if token:
        db.insert_token(token, bearer_token, password)
        db.delete_old_tokens()


def clean_data(params: dict) -> dict:
    return {k: v for k, v in params.items() if v is not None and v != ""}


def base_url(sandbox: bool | None = False) -> str:
    return config.TENET_GATEWAY_SANDBOX_URL if sandbox else config.TENET_GATEWAY_URL


def find_request(
    contexts: list[GatewayRequestContext],
    request_type: str | None = None,
) -> GatewayRequestContext | None:
    request_types = {request_type} if request_type else {"pay", "status"}
    return next(
        (c for c in reversed(contexts) if c.request_type in request_types),
        None,
    )

def verify_gateway_callback(body: bytes, signature: str | None, password: str) -> bool:
    if not signature:
        return False

    try:
        algo, received_signature = signature.split("=", 1)
    except ValueError:
        return False

    expected_signature = hmac.new(
        key=password.encode("utf-8"),
        msg=body,
        digestmod=hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(received_signature, expected_signature)


def build_requisites(response: dict, method: str) -> dict[str, bool | Any] | None:
    requisites = response.get("auth_scenario", {})

    match method:
        case "sbp_aquiring":
            gateway_requisite_data = requisites.get("nspk-redirect", {})
            result = {
                "link": gateway_requisite_data.get("redirect_url"),
                "deeplink": True
            }
            return result

    return None

