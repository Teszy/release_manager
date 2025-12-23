from unittest.mock import MagicMock

import pytest

from release_manager.api.jira_webhooks import JiraWebhooksClient
from tests.api.conftest import assert_logged, mock_jira_response, patch_undecorated

# ─────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────


@pytest.fixture
def config():
    """Provide dummy config object for testing JiraWebhooksClient."""

    class DummyConfig:
        jira_webhook_url = "http://test-jira.com/webhook"
        jira_webhook_secret = "secret123"

    return DummyConfig()


@pytest.fixture
def client(config):
    """Instantiate JiraWebhooksClient with dummy config."""
    return JiraWebhooksClient(config)


@pytest.fixture
def mock_logger(mocker):
    return mocker.patch("release_manager.api.jira_webhooks.logger")


# ─────────────────────────────────────────────────────────────
# Tests for send_request
# ─────────────────────────────────────────────────────────────


class TestSendRequest:
    """Tests for the send_request() method of JiraWebhooksClient."""

    def test_successful_request(self, mocker, client, mock_logger):
        """Should send payload and return successful response."""
        # Patch undecorated send_request so we skip @http_error_handler
        patch_undecorated(client, mocker, "send_request")

        mock_response = mock_jira_response(mocker, 200, "success")
        mock_post = mocker.patch("requests.post", return_value=mock_response)

        payload = {"key": "value"}
        response = client.send_request(payload)

        # Assert request was made correctly
        mock_post.assert_called_once_with(client.url, headers=client.headers, json=payload, timeout=client.timeout)
        assert response.status_code == 200
        assert response.text == "success"

        # Assert logs
        assert_logged(mock_logger, ["[Jira Webhook] Sending Jira webhook request to", "Received response with status code"], method="info")

    @pytest.mark.parametrize("status_code", [400, 401, 500], ids=lambda c: f"status_{c}")
    def test_request_http_error(self, mocker, client, status_code, mock_logger):
        """Should raise error on non-2xx responses and log appropriately."""
        mock_response = mock_jira_response(mocker, status_code, "fail")
        mocker.patch("requests.post", return_value=mock_response)

        with pytest.raises(Exception) as exc:
            client.send_request({"bad": "payload"})

        # Assert error message contains status
        assert str(status_code) in str(exc.value)

        # Assert logs
        assert_logged(mock_logger, ["[Jira Webhook] Sending Jira webhook request to", "Received response with status code %s"], method="info")


# ─────────────────────────────────────────────────────────────
# Tests for wait_for_webhook_completion
# ─────────────────────────────────────────────────────────────


class TestWaitForWebhookCompletion:
    """Tests for the wait_for_webhook_completion() method."""

    def test_condition_met_first_try(self, client):
        """Should return immediately when condition is satisfied on first fetch."""
        fetch_fn = MagicMock(return_value=["done"])

        def condition_fn(issues):
            return "done" in issues

        result = client.wait_for_webhook_completion(fetch_fn, condition_fn, timeout=5, poll_interval=1)
        assert result == ["done"]
        fetch_fn.assert_called_once()

    def test_condition_met_after_retries(self, client):
        """Should retry until condition becomes true."""
        calls = [{"issues": []}, {"issues": ["done"]}]
        fetch_fn = MagicMock(side_effect=[calls[0]["issues"], calls[1]["issues"]])

        def condition_fn(issues):
            return "done" in issues

        result = client.wait_for_webhook_completion(fetch_fn, condition_fn, timeout=5, poll_interval=0)
        assert result == ["done"]
        assert fetch_fn.call_count == 2

    def test_condition_not_met_timeout(self, client):
        """Should timeout and return last fetch if condition never met."""
        fetch_fn = MagicMock(return_value=["not-done"])

        def condition_fn(issues):
            return "done" in issues

        result = client.wait_for_webhook_completion(fetch_fn, condition_fn, timeout=1, poll_interval=0)
        assert result == ["not-done"]
        assert fetch_fn.call_count > 1

    def test_returns_final_fetch_on_timeout(self, client):
        """Should return final fetch result even if condition not satisfied."""
        calls = iter([["try1"], ["try2"], ["final"]])
        fetch_fn = MagicMock(side_effect=lambda: next(calls, ["final"]))

        def condition_fn(issues):
            return False

        result = client.wait_for_webhook_completion(fetch_fn, condition_fn, timeout=1, poll_interval=0)
        assert result == ["final"]
