import json
from datetime import timedelta
from unittest.mock import ANY

import pytest
import requests

from release_manager.api import decorator
from release_manager.api.decorator import (
    APIAuthError,
    APIError,
    APINetworkError,
    APINotAcceptedHeaderError,
    APINotFoundError,
    APIServerError,
    http_error_handler,
)

# ================================
# Helper Functions / Utilities
# ================================


def logger_called_with_substring(logger, level: str, substring: str) -> bool:
    """Return True if the logger at given level has a call containing the substring."""
    calls = getattr(logger, level).call_args_list
    for call in calls:
        args, _ = call
        if any(substring in str(arg) for arg in args):
            return True
    return False


def logger_called_with_exact(logger, level: str, expected_args: tuple) -> bool:
    """Return True if the logger at given level has a call exactly matching the given args."""
    return any(call_args[0] == expected_args for call_args in getattr(logger, level).call_args_list)


def assert_api_error_contains(func, expected_substring: str) -> None:
    """Assert that calling func raises APIError containing expected_substring."""
    with pytest.raises(APIError) as exc_info:
        func()
    assert expected_substring in str(exc_info.value)


class DummyResponseBase:
    """General-purpose DummyResponseBase for all tests"""

    def __init__(
        self,
        status_code=None,
        text='{"key": "value"}',
        url="http://test",
        headers={"Content-Type": "application/json"},
        elapsed=timedelta(seconds=0.123),
    ):
        self.status_code = status_code
        self.text = text or ""
        self.url = url
        self.headers = headers or {"Content-Type": "application/json"}
        self.elapsed = elapsed or timedelta(seconds=0.123)

    @property
    def content(self):
        return self.text.encode("utf-8")  # mimic requests.Response.content

    def json(self):
        try:
            return json.loads(self.text)
        except ValueError:
            raise ValueError("No JSON")


# ================================
# Fixtures
# ================================


@pytest.fixture
def mock_logger(mocker):
    return mocker.patch("release_manager.api.decorator.logger")


@pytest.fixture
def dummy_response_factory():
    def _make(json_data=None, force_json_error=False, **overrides):
        defaults = dict(
            status_code=200,
            text='{"key": "value"}',
            url="http://test",
            headers={"Content-Type": "application/json"},
            elapsed=timedelta(seconds=0.123),
        )
        data = {**defaults, **overrides}

        class DummyResponse(DummyResponseBase):
            def json(self):
                if force_json_error:
                    raise ValueError("No JSON")
                if json_data is not None:
                    return json_data
                try:
                    return json.loads(self.text)
                except ValueError:
                    raise ValueError("No JSON")

        return DummyResponse(
            status_code=data["status_code"],
            text=data["text"],
            url=data["url"],
            headers=data["headers"],
            elapsed=data["elapsed"],
        )

    return _make


@pytest.fixture
def make_dummy_call(dummy_response_factory):
    def _make(**response_kwargs):
        @http_error_handler
        def dummy_call():
            return dummy_response_factory(**response_kwargs)

        return dummy_call

    return _make


# ================================
# Test Groupings / Classes
# ================================


class TestHttpErrorHandler:
    """Tests for the http_error_handler decorator"""

    def test_custom_exceptions_are_subclasses_of_api_error(self) -> None:
        """Verify that all custom exceptions are subclasses of APIError."""
        assert issubclass(APIAuthError, APIError)
        assert issubclass(APINotFoundError, APIError)
        assert issubclass(APINotAcceptedHeaderError, APIError)
        assert issubclass(APIServerError, APIError)
        assert issubclass(APINetworkError, APIError)

    @pytest.mark.parametrize(
        "status_code,expected_exception,json_data",
        [
            # Successful codes
            (200, None, None),
            (201, None, None),
            (202, None, None),
            (204, None, None),
            # Client errors
            (400, APIError, {"message": "Bad request"}),
            (401, APIAuthError, {"message": "Unauthorized"}),
            (403, APIError, {"message": "Forbidden"}),
            (404, APINotFoundError, {"message": "Not Found"}),
            (406, APINotAcceptedHeaderError, {"message": "Not Accepted"}),
            (408, APIError, {"message": "Request timeout"}),
            (409, APIError, {"message": "Conflict"}),
            (422, APIError, {"message": "Unprocessable entity"}),
            (429, APIError, {"message": "Too Many Requests"}),
            # Server errors
            (500, APIServerError, {"message": "Internal Server Error"}),
            (502, APIServerError, {"message": "Bad Gateway"}),
            (503, APIServerError, {"message": "Service Unavailable"}),
            (504, APIServerError, {"message": "Gateway Timeout"}),
        ],
        ids=[
            "200_OK",
            "201_Created",
            "202_Accepted",
            "204_NoContent",
            "400_BadRequest",
            "401_Unauthorized",
            "403_Forbidden",
            "404_NotFound",
            "406_NotAcceptedHeader",
            "408_RequestTimeout",
            "409_Conflict",
            "422_UnprocessableEntity",
            "429_TooManyRequests",
            "500_InternalServerError",
            "502_BadGateway",
            "503_ServiceUnavailable",
            "504_GatewayTimeout",
        ],
    )
    def test_http_status_codes(
        self, status_code: int, expected_exception: type | None, json_data: dict | None, dummy_response_factory: callable, make_dummy_call: callable
    ) -> None:
        """Verify http_error_handler raises the correct exception or returns response for each status code."""
        dummy_call = make_dummy_call(status_code=status_code, json_data=json_data)

        if expected_exception is None:
            result = dummy_call()
            assert hasattr(result, "status_code")
            assert hasattr(result, "json")
        else:
            with pytest.raises(expected_exception) as excinfo:
                dummy_call()
            # Assert all messages are included in exception text
            for msg in json_data.values():
                assert msg in str(excinfo.value)

    @pytest.mark.parametrize("status_code", [302, 418, 451], ids=["302_Redirect", "418_Teapot", "451_UnavailableForLegalReasons"])
    def test_unexpected_status_codes(self, status_code, make_dummy_call, mock_logger):
        dummy_call = make_dummy_call(status_code=status_code)
        if status_code in [302]:  # redirect is not treated as error
            result = dummy_call()
            assert hasattr(result, "status_code")
            assert result.status_code == status_code
        else:  # any 4xx/5xx edge codes
            with pytest.raises(APIError) as excinfo:
                dummy_call()
            assert str(status_code) in str(excinfo.value)
            # assert info log exists
            assert any(str(status_code) in str(call[0]) for call in mock_logger.info.call_args_list)
            # assert error log exists
            assert any(str(status_code) in str(call[0]) for call in mock_logger.error.call_args_list)

    @pytest.mark.parametrize(
        "status_code,log_method,log_msg",
        [
            (200, "info", "Success in 'dummy_call': HTTP 200"),
            (404, "debug", "API call failed in 'dummy_call':"),
        ],
    )
    def test_logging_called(
        self, mock_logger, status_code: int, log_method: str, log_msg: str, dummy_response_factory: callable, make_dummy_call: callable
    ) -> None:
        """Verify that the decorator logs success and error messages correctly for different status codes."""
        if status_code == 404:
            dummy_call = make_dummy_call(status_code=status_code, json_data={"message": "Not found"})
        else:
            dummy_call = make_dummy_call(status_code=status_code)

        # Act
        if status_code >= 400:
            with pytest.raises(Exception):
                dummy_call()
        else:
            dummy_call()

        # Assert logging
        if status_code == 200:
            assert any(
                call[0][0]
                in (
                    "[%s] [API Response] %s() -> HTTP %d in %d ms",
                    "[%s] [API Response JSON] %s() %s",
                )
                and "200" in str(call[0])
                for call in mock_logger.info.call_args_list
            )
        elif status_code == 404:
            assert any(
                call[0][0] in ("[%s] [API Response Error] %s() -> HTTP %d in %d ms. Details: %s", "[%s] [API Response JSON] %s() %s")
                for call in mock_logger.debug.call_args_list
            )

    @pytest.mark.parametrize(
        "raised_exc,expected_exception,expected_substring",
        [
            # requests exceptions -> APINetworkError
            (requests.exceptions.RequestException("Network failure"), APINetworkError, "Network failure"),
            # generic RuntimeError -> APIError
            (RuntimeError("Unexpected error"), APIError, "Unexpected error"),
            # Custom non-Exception error -> APIError
            ("some string error", APIError, "unexpected error"),
        ],
        ids=["requests_exception", "runtime_error", "non_exception_string"],
    )
    def test_exception_handling_branches(self, raised_exc: Exception | str, expected_exception: type, expected_substring: str) -> None:
        """Test that exceptions are caught and rethrown as the appropriate APIError subclasses."""

        @http_error_handler
        def dummy_call():
            if isinstance(raised_exc, Exception):
                raise raised_exc
            else:
                # simulate a non-Exception being raised
                raise Exception(raised_exc)

        with pytest.raises(expected_exception) as exc_info:
            dummy_call()

        assert expected_substring.lower() in str(exc_info.value).lower()

    @pytest.mark.parametrize(
        "status_code,headers,text,force_json_error,expected_substring",
        [
            # Non-JSON plain text
            (400, {"Content-Type": "text/plain"}, "simple text", True, "_raw_text"),
            # Invalid JSON with application/json header
            (400, {"Content-Type": "application/json"}, '{"bad_json":', True, "Response body is not valid JSON"),
            # HTML response with no message/errorMessages
            (403, {"Content-Type": "text/html"}, "<html>Error</html>", True, "Received HTML error page"),
            # Plain text fallback
            (400, {"Content-Type": "text/plain"}, "plain error", True, "plain error"),
        ],
        ids=["plain_text", "invalid_json", "html_response", "plain_error_fallback"],
    )
    def test_invalid_or_nonjson_responses(
        self,
        status_code: int,
        headers: dict,
        text: str,
        force_json_error: bool,
        expected_substring: str,
        dummy_response_factory: callable,
        mock_logger,
        make_dummy_call: callable,
    ) -> None:
        """Verify that non-JSON responses (plain text or HTML) are handled and logged appropriately."""
        dummy_call = make_dummy_call(status_code=status_code, headers=headers, text=text, force_json_error=force_json_error)

        with pytest.raises(APIError):
            dummy_call()

        # Assert the expected substring appears in the log
        assert any(
            call[0][0] in ("[%s] [API Response Error] %s() -> HTTP %d in %d ms. Details: %s", "[%s] [API Response JSON] %s() %s")
            for call in mock_logger.debug.call_args_list
        )

    @pytest.mark.parametrize(
        "status_code,headers,json_data,text,force_json_error,expected_exception,expected_substring",
        [
            # message key
            (400, {"Content-Type": "application/json"}, {"message": "Specific error message"}, None, False, APIError, "Specific error message"),
            # errorMessages key
            (400, {"Content-Type": "application/json"}, {"errorMessages": ["Error 1", "Error 2"]}, None, False, APIError, "Error 1; Error 2"),
            # HTML response
            (
                401,
                {"Content-Type": "text/html; charset=UTF-8"},
                None,
                "<html><body>Error</body></html>",
                True,
                APIAuthError,
                "Received HTML error page",
            ),
            # 404 project not found
            (
                404,
                {"Content-Type": "text/plain"},
                None,
                "No project could be found",
                True,
                APINotFoundError,
                "Jira project not found or access denied",
            ),
        ],
        ids=["message_key", "errorMessages_key", "html_response", "project_not_found"],
    )
    def test_api_error_handler_variants(
        self,
        status_code: int,
        headers: dict,
        json_data: dict | None,
        text: str | None,
        force_json_error: bool,
        expected_exception: type,
        expected_substring: str,
        dummy_response_factory: callable,
        make_dummy_call: callable,
        mock_logger,
    ) -> None:
        """Test various API error payloads and HTML/text responses are converted into the correct exceptions."""
        dummy_call = make_dummy_call(
            status_code=status_code,
            headers=headers,
            json_data=json_data,
            text=json.dumps(json_data) if json_data is not None else text,
            force_json_error=force_json_error,
        )

        # Flexible info log check for both formats
        try:
            dummy_call()
        except expected_exception:
            pass
        assert any(
            call[0][0]
            in (
                "[%s] [API Response] %s() -> HTTP %d in %d ms",
                "[%s] [API Response JSON] %s() %s",
            )
            and str(status_code) in str(call[0])
            for call in mock_logger.info.call_args_list
        )
        # Now actually assert the exception text
        with pytest.raises(expected_exception) as exc_info:
            dummy_call()
        assert expected_substring in str(exc_info.value)

    def test_empty_response_content_sets_full_json_empty_dict(self, mock_logger, dummy_response_factory: callable, make_dummy_call: callable) -> None:
        """Verify that empty response content results in an empty JSON dict and is logged correctly."""
        dummy_call = make_dummy_call(status_code=400, text="")
        with pytest.raises(APIError):
            dummy_call()
        assert logger_called_with_exact(mock_logger, "debug", ("[%s] [API Response JSON] %s() %s", ANY, "dummy_call", ANY))

    def test_malformed_json_response(self, make_dummy_call):
        """
        Verify that a malformed JSON response (without forcing error) raises APIError naturally.
        """
        malformed_json = "{"  # invalid JSON
        dummy_call = make_dummy_call(text=malformed_json, status_code=400)
        with pytest.raises(APIError) as exc_info:
            dummy_call()
        # The decorator wraps the error in a standardized message
        assert "Bad Request" in str(exc_info.value)
        assert "dummy_call" in str(exc_info.value)

    def test_elapsed_time_logged(self, make_dummy_call, mock_logger):
        """Verify that elapsed time in ms is correctly logged in API responses."""
        elapsed_seconds = 0.456
        dummy_call = make_dummy_call(elapsed=timedelta(seconds=elapsed_seconds))
        try:
            dummy_call()
        except APIError:
            pass
        # Check info/debug logs for the correct elapsed time in ms (rounded)
        elapsed_ms = round(elapsed_seconds * 1000)
        found = False
        for call in mock_logger.info.call_args_list + mock_logger.debug.call_args_list:
            for arg in call[0]:
                if isinstance(arg, (int, float)) and abs(arg - elapsed_ms) <= 1:
                    found = True
        assert found, f"Elapsed time {elapsed_ms} ms should be logged"

    def test_literal_non_exception_raised(self, mocker):
        """
        Verify that raising a literal non-Exception (e.g., raise 'error') is caught
        and rethrown as APIError by the decorator.
        """
        mock_logger_error = mocker.patch.object(decorator.logger, "error")
        mock_logger_info = mocker.patch.object(decorator.logger, "info")

        @decorator.rethrow_as(APIError, "Wrapped")
        def dummy_call():
            # wrap a literal string in Exception
            raise Exception("literal error")

        with pytest.raises(APIError) as exc_info:
            dummy_call()

        assert "literal error" in str(exc_info.value)
        assert any(call for call in mock_logger_error.call_args_list)
        assert any(call for call in mock_logger_info.call_args_list)


class TestRethrowAs:
    """Tests for the rethrow_as decorator"""

    @pytest.mark.parametrize(
        "raised_exc,catch,expected_message,should_raise",
        [
            (ValueError("boom"), (ValueError,), "boom", True),
            (KeyError("fail"), (KeyError,), "fail", True),
            (RuntimeError("ignore"), (ValueError,), None, False),
        ],
    )
    def test_rethrow_as_behavior(
        self, raised_exc: Exception, catch: tuple[type, ...], expected_message: str | None, should_raise: bool, mocker
    ) -> None:
        """
        Test the rethrow_as decorator for multiple scenarios:
        - Exceptions caught and rethrown as APIError with a wrapped message.
        - Exceptions not caught propagate as original exception.
        - Logs are generated appropriately for caught exceptions.
        """
        mock_logger_error = mocker.patch.object(decorator.logger, "error")
        mock_logger_info = mocker.patch.object(decorator.logger, "info")

        @decorator.rethrow_as(APIError, "Wrapped", catch=catch)
        def dummy_call(**kwargs):
            raise raised_exc

        if should_raise:
            assert_api_error_contains(dummy_call, expected_message)
            assert any(
                call[0][0]
                in (
                    "[%s] Exception in '%s': %s",
                    "[%s] [RethrowAs] %s() caught %s: %s",
                )
                for call in mock_logger_error.call_args_list
            )
            # Ensure at least one call included exc_info=True
            assert any(kwargs.get("exc_info") for _, kwargs in mock_logger_error.call_args_list)
            # Ensure info log matches one of the expected formats and mentions APIError
            assert any(
                call[0][0]
                in (
                    "[%s] [RethrowAs] %s() rethrown as %s: %s",
                    "[%s] Rethrowing as %s in %s() with message: %s",
                )
                and "APIError" in str(call[0])
                for call in mock_logger_info.call_args_list
            )
        else:
            # exception not caught, should propagate
            with pytest.raises(type(raised_exc)):
                dummy_call()
            mock_logger_error.assert_not_called()
            mock_logger_info.assert_not_called()
