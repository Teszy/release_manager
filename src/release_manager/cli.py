"""
CLI entry point for triggering the release process.

This script parses command-line arguments, loads configuration, and executes
the release process logic. It includes robust exception handling for expected
errors (e.g., missing environment variables, API errors) and logs relevant
output for troubleshooting and auditing.
"""

import argparse
import logging
import sys
from typing import NoReturn

from release_manager.config.config import Config
from release_manager.config.logging_config import setup_logging
from release_manager.core.context import ReleaseOptions
from release_manager.core.core import run_release_process
from release_manager.core.exceptions import APIError, JSONParseError, MissingEnvVarError, ReleaseError

logger = logging.getLogger(__name__)


class LoggingArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise MissingEnvVarError(f"Argument parsing error: {message}")


def parse_args() -> ReleaseOptions:
    """
    Parse command-line arguments and convert them into a structured ReleaseOptions object.

    Command-line arguments:
        --head-tag (str): Required. The Git tag to process as the release head.
        --base-tag (str): Optional. Overrides the auto-detected base tag (e.g., last prod tag).
        --github-owner (str): Required. GitHub organization or user name.
        --github-repo (str): Required. GitHub repository name.
        --enable-jira (flag): Optional. Enable Jira integration for release and issue processing.
        --env (str): Required. Target environment for the release process. Choices: "int", "prod".
        --release-phase (str): Required. Specify which phase of the release process to run. Choices: "prepare", "finalize".

    Returns:
        ReleaseOptions: An object containing parsed CLI arguments.
    """
    parser = LoggingArgumentParser(description="Create GitHub releases with Jira release version creation.")
    head_tag_arg = "--head-tag"
    base_tag = "--base-tag"
    github_owner_arg = "--github-owner"
    github_repo_arg = "--github-repo"
    enable_jira_arg = "--enable-jira"
    env_arg = "--env"
    release_phase_arg = "--release-phase"
    parser.add_argument(head_tag_arg, required=True, help="Git tag to process (e.g., dev-1.0.0)")
    parser.add_argument(base_tag, help="Override the automatically detected prod tag with this value.")
    parser.add_argument(github_owner_arg, required=True, help="GitHub owner or organization name.")
    parser.add_argument(github_repo_arg, required=True, help="GitHub repository name.")
    parser.add_argument(enable_jira_arg, action="store_true", help="Include Jira release and issue processing.")
    parser.add_argument(env_arg, choices=["int", "prod"], required=True, help="Target environment for the release process.")
    parser.add_argument(release_phase_arg, choices=["prepare", "finalize"], required=True, help="Specify which phase of the release process to run.")
    args = parser.parse_args()

    options = ReleaseOptions(
        head_tag=args.head_tag,
        base_tag=args.base_tag,
        github_owner=args.github_owner,
        github_repo=args.github_repo,
        enable_jira=args.enable_jira,
        env=args.env,
        release_phase=args.release_phase,
    )

    logger.info("Processing release manager with args:")
    for arg_name, value in vars(args).items():
        logger.info(" -> Argument %s: %s", arg_name, value)

    return options


def main():
    """
    Main function to initialize, parse, configure, and run the release process.

    Flow:
        1. Initialize logging with defaults.
        2. Parse CLI arguments into a ReleaseOptions object.
        3. Load environment-based configuration.
        4. Adjust logging if overridden in config.
        5. Execute release logic using options and config.

    Handles and logs expected exceptions such as API errors, configuration issues, and
    parsing failures. Exits with code 1 on error, 0 on success.
    """
    # Step 1: Setup basic logging early with default log level
    setup_logging()

    try:
        logger.info("=" * 60)
        logger.info("🚀 Starting Release Manager Script Execution")
        logger.info("=" * 60)
        # Step 2: parse arguments - this may raise ValueError
        options: ReleaseOptions = parse_args()

        # Step 3: Load config — this may raise MissingEnvVarError
        config = Config.load(options.enable_jira)

        # Step 4: Upgrade logger level if config has a specific setting
        if config.log_level:
            logging.getLogger().setLevel(config.log_level)

        # Step 5: Run the release logic
        run_release_process(options, config)
    except (APIError, ReleaseError, EnvironmentError, JSONParseError) as e:
        logger.exception("Handled error: %s", e)
        sys.exit(1)
    except Exception as e:  # pylint: disable=broad-except
        logger.critical("Unexpected error occurred: %s", e, exc_info=True)  # Last resort fallback
        sys.exit(1)
    else:
        logger.info("=" * 60)
        logger.info("✅ Release process completed successfully.")
        logger.info("=" * 60)
        sys.exit(0)


if __name__ == "__main__":
    main()
