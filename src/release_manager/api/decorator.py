"""Decorators module for API calls, providing utilities for error handling and response processing."""

import json
import logging
from functools import wraps
from typing import Any, Callable, Iterable, ParamSpec, Tuple, Type, TypeVar, cast

import requests

from release_manager.api.types import JSONDict
from release_manager.core.exceptions import (
    APIAuthError,
    APIError,
    APINetworkError,
    APINotAcceptedHeaderError,
    APINotFoundError,
    APIServerError,
)

logger = logging.getLogger(__name__)

P = ParamSpec("P")


def http_error_handler(func: Callable[P, requests.Response]) -> Callable[P, requests.Response]:
    """
    Decorator to wrap API calls to handle HTTP errors and exceptions.

    Logs relevant information and raises custom exceptions based on HTTP status codes
    or network errors, ensuring consistent error handling for API interactions.
    """

    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> requests.Response:
        # Generate or propagate correlation ID for tracing
        req_id = kwargs.get("req_id") or f"req-{id(kwargs) % 10000}"

        # Log API request start
        url = None
        if "url" in kwargs:
            url = kwargs["url"]
        elif args:
            # Try to guess URL from positional args (requests' first arg is usually url)
            if isinstance(args[0], str) and args[0].startswith("http"):
                url = args[0]
        logger.info("[%s] [API Request] %s() %s", req_id, func.__name__, f"url={url}" if url else "")

        # Optionally log request body at DEBUG
        body = None
        for k in ("json", "data", "body"):
            if k in kwargs:
                body = kwargs[k]
                break
        if body is not None:
            try:
                logger.debug("[%s] [API Request Body] %s() %s", req_id, func.__name__, json.dumps(body, indent=2, ensure_ascii=False))
            except (TypeError, ValueError):
                logger.debug("[%s] [API Request Body] %s() <non-serializable>", req_id, func.__name__)

        try:
            response = func(*args, **kwargs)
            # Handle response content
            if not response.content.strip():
                full_json = {}
            elif "application/json" in response.headers.get("Content-Type", ""):
                try:
                    full_json = response.json()
                except (json.JSONDecodeError, ValueError):
                    logger.debug("[%s] Response body is not valid JSON, storing as text", req_id)
                    full_json = {"_raw_text": response.text}
            else:
                logger.debug("[%s] Non-JSON response, storing as text", req_id)
                full_json = {"_raw_text": response.text}
            elapsed_ms = int(response.elapsed.total_seconds() * 1000)
            logger.info("[%s] [API Response] %s() -> HTTP %d in %d ms", req_id, func.__name__, response.status_code, elapsed_ms)

            # Build structured response summary
            response_summary: JSONDict | str = {}
            status_code = response.status_code

            # Handle redirects (3XX)
            if 300 <= status_code < 400:
                logger.info(
                    "[%s] [API Redirect] %s() -> HTTP %d URL: %s", req_id, func.__name__, status_code, response.headers.get("Location", "<unknown>")
                )
                return response

            if 200 <= response.status_code < 300:
                # Structured summary at DEBUG
                if isinstance(full_json, dict):
                    full_json_typed = cast(dict[Any, Any], full_json)
                    for k in list(full_json_typed)[:5]:
                        value = full_json_typed[k]
                        if isinstance(value, list):
                            response_summary[k] = f"list(len={len(cast(list[Any], value))})"
                        elif isinstance(value, dict):
                            response_summary[k] = f"dict(keys={list(cast(Iterable[Any], value.keys()))[:3]})"
                        else:
                            response_summary[k] = value
                elif isinstance(full_json, list):
                    response_summary = {"list_length": len(cast(list[Any], full_json)), "first_items": full_json[:3]}
                else:
                    response_summary = str(full_json)[:200]
                logger.debug("[%s] [API Response Summary] %s() %s", req_id, func.__name__, json.dumps(response_summary, indent=2, ensure_ascii=False))
                # Log full JSON at DEBUG (pretty-printed)
                try:
                    logger.debug("[%s] [API Response JSON] %s() %s", req_id, func.__name__, json.dumps(full_json, indent=2, ensure_ascii=False))
                except (TypeError, ValueError):
                    logger.debug("[%s] [API Response JSON] %s() <non-serializable>", req_id, func.__name__)
                return response

            # HTTP error cases
            json_payload = full_json
            if isinstance(json_payload, dict) and "message" in json_payload:
                message = cast(str, json_payload["message"])
            elif isinstance(json_payload, dict) and "errorMessages" in json_payload:
                message = "; ".join(cast(Iterable[str], json_payload["errorMessages"]))
            elif response.headers.get("Content-Type", "").startswith("text/html"):
                logger.debug("[%s] Received HTML error page", req_id)
                message = "Received HTML error page (unauthorized or mis-routed request)"
            else:
                # fallback: use the response text if summary is empty
                message = response.text if hasattr(response, "text") else str(response_summary)

            status_messages = {
                400: "⚠️ Bad Request",
                401: "🔒 Unauthorized",
                403: "🚫 Forbidden",
                404: "❓ Not Found",
                406: "‼️ Not Acceptable",
                408: "⏱️ Timeout",
                409: "⚔️ Conflict",
                422: "📦 Unprocessable Entity",
                429: "📈 Rate Limit Exceeded",
                500: "💥 Internal Server Error",
                502: "🌐 Bad Gateway",
                503: "🔧 Service Unavailable",
                504: "📡 Gateway Timeout",
            }

            reason = status_messages.get(status_code, f"HTTP {status_code} Error")
            logger.error("[%s] [API Error] %s() -> %s: %s", req_id, func.__name__, reason, message)
            logger.error("[%s] [API Error Details] url=%s, status=%d, headers=%s", req_id, response.url, status_code, dict(response.headers))
            logger.debug(
                "[%s] [API Error Response Summary] %s() %s", req_id, func.__name__, json.dumps(response_summary, indent=2, ensure_ascii=False)
            )
            try:
                logger.debug("[%s] [API Response JSON] %s() %s", req_id, func.__name__, json.dumps(full_json, indent=2, ensure_ascii=False))
            except (TypeError, ValueError):
                logger.debug("[%s] [API Response JSON] %s() <non-serializable>", req_id, func.__name__)

            error_message = f"{reason} in '{func.__name__}': {message} URL: {response.url} | Status: {status_code}"

            if status_code == 401:
                raise APIAuthError(error_message)
            elif status_code == 404:
                if "No project could be found" in response.text:
                    raise APINotFoundError(
                        f"Jira project not found or access denied in '{func.__name__}'. "
                        f"Verify your project key and API token permissions.\n"
                        f"URL: {response.url} | Status: {status_code}"
                    )
                raise APINotFoundError(error_message)
            elif status_code == 406:
                raise APINotAcceptedHeaderError(error_message)
            elif 500 <= status_code < 600:
                raise APIServerError(error_message)
            else:
                raise APIError(error_message)

        except requests.exceptions.RequestException as e:
            logger.error("[%s] [API Network Error] %s() Network error: %s", req_id, func.__name__, e, exc_info=True)
            raise APINetworkError(f"Network error in '{func.__name__}': {e}") from e
        except (APIAuthError, APINotFoundError, APINotAcceptedHeaderError, APIServerError, APIError):
            # Re-raise to avoid swallowing or replacing
            raise
        except Exception as e:
            logger.error("[%s] [API Unexpected Error] %s() Unexpected error: %s", req_id, func.__name__, e, exc_info=True)
            raise APIError(f"Unexpected error in '{func.__name__}': {e}") from e

    return wrapper


T = TypeVar("T")


def rethrow_as(
    wrap_with: Type[Exception], msg: str, catch: Tuple[Type[BaseException], ...] = (Exception,)
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """
    Decorator to wrap matching exceptions raised in a function and rethrow them as a custom exception.

    Args:
        wrap_with: The exception class to raise if a caught exception occurs.
        msg: Contextual message to include in the raised exception.
        catch: A tuple of exception types to catch.

    Returns:
        A decorator that wraps the function and rethrows matching exceptions.
    """

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            req_id = kwargs.get("req_id") or f"req-{id(kwargs) % 10000}"
            try:
                return func(*args, **kwargs)
            except catch as e:
                logger.error("[%s] Exception in '%s': %s", req_id, func.__name__, e, exc_info=True)
                logger.info("[%s] Rethrowing as %s in %s() with message: %s", req_id, wrap_with.__name__, func.__name__, msg)
                raise wrap_with(f"{msg}: {e}") from e

        return wrapper

    return decorator
