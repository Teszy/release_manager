"""
Core orchestration logic for managing the software release process.

This module integrates GitHub and Jira interactions to:
- Identify the relevant commit range between a 'prod-*' and a given development tag.
- Extract Jira issue keys from commits.
- Create or update Jira versions and associate issues.
- Generate and publish GitHub releases with issue summaries.

It provides the main CLI entry points for parsing arguments, configuring clients, and triggering release steps.
"""

import logging

from release_manager.config.config import Config
from release_manager.core.context import GitHubContext, ReleaseOptions
from release_manager.core.exceptions import InvalidEnvVarError
from release_manager.integrations.github_release import create_github_release, prepare_github_release, publish_github_release, setup_github_context
from release_manager.integrations.jira_release import finalize_jira_release, handle_jira_release
from release_manager.utils.formatting import generate_github_release_description

logger = logging.getLogger(__name__)


def handle_prepare_phase(options: ReleaseOptions, config: Config, github_context: GitHubContext) -> None:
    head_tag = options.head_tag
    logger.info(
        "Starting release process for Git tag: %s %s.", head_tag, "with Jira integration" if options.enable_jira else "without Jira integration"
    )

    commits = prepare_github_release(github_context, head_tag)

    jira_release_data = handle_jira_release(
        options.enable_jira,
        config,
        github_context,
        commits,
    )

    release_body: str = generate_github_release_description(github_context.client.base_url, commits, jira_release_data)

    create_github_release(github_context, release_body)


def handle_finalize_phase(options: ReleaseOptions, config: Config, github_context: GitHubContext) -> None:
    logger.info("Finalizing release...")

    publish_github_release(github_context)
    if options.enable_jira:
        finalize_jira_release(config, github_context)


def run_release_process(options: ReleaseOptions, config: Config) -> None:
    github_context: GitHubContext = setup_github_context(config, options)

    if options.env == "int" and options.release_phase == "prepare":
        handle_prepare_phase(options, config, github_context)
    elif options.env == "prod" and options.release_phase == "finalize":
        handle_finalize_phase(options, config, github_context)
    else:
        logger.error("Unsupported operation for env=%s and phase=%s", options.env, options.release_phase)
        raise InvalidEnvVarError(f"Invalid env-phase combination: {options.env}-{options.release_phase}")
