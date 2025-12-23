"""
Configuration management for the release manager application.

Loads required environment variables and provides validated access to configuration values.
Automatically loads a .env file in development environments and enforces presence of
critical settings required for Jira and GitHub integration.
"""

import json
import logging
import os
from dataclasses import dataclass
from typing import cast

from dotenv import load_dotenv

from release_manager.core.exceptions import MissingEnvVarError

logger = logging.getLogger(__name__)

DEFAULT_LOG_LEVEL = "INFO"


@dataclass(frozen=True)
class Config:
    """
    Immutable configuration class that validates and stores environment variables.

    Raises:
        MissingEnvVarError: If any required environment variable is missing or invalid.
    """

    REQUIRED_ENV_VARS = [
        "GITHUB_URL",
        "GITHUB_TOKEN",
    ]

    OPTIONAL_ENV_VARS = [
        "JIRA_API_PROJECT_KEY",
        "JIRA_API_URL",
        "JIRA_API_TOKEN",
        "JIRA_API_EMAIL",
        "JIRA_WEBHOOK_URL",
        "JIRA_WEBHOOK_SECRET",
        "LOG_LEVEL",
    ]

    jira_api_project_key: str
    jira_api_url: str
    jira_api_token: str
    jira_api_email: str
    jira_webhook_url: str
    jira_webhook_secret: str
    github_url: str
    github_token: str
    log_level: str

    @classmethod
    def load(cls, enable_jira: bool = False) -> "Config":
        """
        Load configuration from environment variables and validate their presence.

        Performs environment-specific loading (e.g., uses .env in 'dev') and verifies
        that all required variables are present. Adds a log level setting with a default fallback.

        Returns:
            Config: An instance of the Config class populated with environment values.

        Raises:
            MissingEnvVarError: If required environment variables are missing or improperly configured.
        """
        logger.info("Checking for required environment variables...")
        if load_dotenv():
            logger.info("Loaded .env file with environment properties.")
        else:
            logger.warning("No .env file found; relying on system environment.")

        missing = [var for var in cls.REQUIRED_ENV_VARS if not os.getenv(var)]
        if missing:
            raise MissingEnvVarError(f"Missing required environment variables: {', '.join(missing)}")

        config_data = {var.lower(): cast(str, os.getenv(var)) for var in cls.REQUIRED_ENV_VARS}

        # Add optional environment variables for Jira configuration
        optional_vars = {var.lower(): cast(str, os.getenv(var)) for var in cls.OPTIONAL_ENV_VARS}
        if not optional_vars.get("log_level"):
            optional_vars["log_level"] = DEFAULT_LOG_LEVEL

        # Jira validation only if enable_jira is True
        if enable_jira:
            jira_fields = [var.lower() for var in cls.OPTIONAL_ENV_VARS if var.startswith("JIRA_API")]
            missing = [field for field in jira_fields if not optional_vars.get(field)]
            if missing:
                raise MissingEnvVarError(f"Jira integration enabled, but missing required variables: {', '.join(missing)}")

        config_data.update(optional_vars)

        redacted_keys = {"jira_api_token", "jira_api_email", "github_token", "jira_webhook_secret", "jira_webhook_url"}
        redacted_config = {k: ("<redacted>" if k in redacted_keys else v) for k, v in config_data.items()}
        logger.info("Configuration data loaded: %s", json.dumps(redacted_config, indent=2))

        return cls(
            jira_api_project_key=config_data["jira_api_project_key"],
            jira_api_url=config_data["jira_api_url"],
            jira_api_token=config_data["jira_api_token"],
            jira_api_email=config_data["jira_api_email"],
            jira_webhook_url=config_data["jira_webhook_url"],
            jira_webhook_secret=config_data["jira_webhook_secret"],
            github_url=config_data["github_url"],
            github_token=config_data["github_token"],
            log_level=config_data["log_level"],
        )
