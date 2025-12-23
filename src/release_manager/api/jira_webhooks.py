import json
import logging
import time
from typing import Any, Callable

import requests

from release_manager.api.decorator import http_error_handler
from release_manager.api.types import JSONDict
from release_manager.config.config import Config

logger = logging.getLogger(__name__)


class JiraWebhooksClient:
    def __init__(self, config: Config):
        self.url = config.jira_webhook_url
        self.headers = {
            "Content-Type": "application/json",
            "X-Automation-Webhook-Token": config.jira_webhook_secret,
        }
        self.timeout = 10

    @http_error_handler
    def send_request(self, json_payload: JSONDict) -> requests.Response:
        """Send a webhook request to resolve Jira issues for a given fix version.

        Args:
            fix_version (str): The fix version string used to identify issues to resolve.

        Returns:
            requests.Response: The HTTP response from the Jira webhook endpoint.
        """
        formatted_json = json.dumps(json_payload, indent=2)
        logger.info("[Jira Webhook] Sending Jira webhook request to %s", self.url)
        logger.debug("Request payload:\n%s", formatted_json)

        response = requests.post(f"{self.url}", headers=self.headers, json=json_payload, timeout=self.timeout)
        logger.info("Received response with status code %s", response.status_code)
        logger.debug("Response content: %s", response.text)
        return response

    def wait_for_webhook_completion(
        self, fetch_fn: Callable[..., Any], condition_fn: Callable[[Any], bool], timeout: int = 30, poll_interval: int = 2
    ) -> Any:
        """Poll until a given condition is met or timeout is reached.

        Args:
            fetch_fn (Callable[..., Any]): A callable function that fetches the current state of issues or data.
            condition_fn (Callable[[Any], bool]): A callable that evaluates whether the desired condition is met.
            timeout (int, optional): Maximum time to wait in seconds before giving up. Defaults to 30.
            poll_interval (int, optional): Time to wait between polls in seconds. Defaults to 2.

        Returns:
            Any: The fetched data from the final call to fetch_fn, either upon meeting the condition or after timeout.
        """
        start = time.time()
        while time.time() - start < timeout:
            issues = fetch_fn()
            if condition_fn(issues):
                return issues
            time.sleep(poll_interval)
        return fetch_fn()
