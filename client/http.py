import time
import requests

from utils.logger import logger


def _safe_json(response: requests.Response) -> dict | list | None:
    try:
        return response.json()
    except ValueError:
        return None


def send_request(method: str, url: str, headers: dict, payload: dict | str) -> dict:
    start_time = time.perf_counter()

    logger.info(f"Gateway request URL: {url}")
    logger.info(f"Gateway request params: {payload}")
    logger.info(f"Gateway request headers: {headers}")

    try:
        if method == "POST":
            response = requests.post(url, headers=headers, json=payload, timeout=30)
        else:
            response = requests.get(url, headers=headers, timeout=30)
        logger.info(f"Gateway response: {response.text}")

        response.raise_for_status()
        result = {
            "status": "ok",
            "status_code": response.status_code,
            "response": response.json()
        }
    except requests.exceptions.HTTPError as http_err:
        error_response = getattr(http_err, "response", None)
        result = {
            "status": "error",
            "error": f"HTTP error: {str(http_err)}",
            "status_code": getattr(http_err.response, "status_code", None),
            "response": _safe_json(error_response) if error_response is not None else None,
        }
    except requests.exceptions.RequestException as e:
        result = {
            "status": "error",
            "error": f"Request error: {str(e)}"
        }
    result["duration"] = round(time.perf_counter() - start_time, 4)
    return result

