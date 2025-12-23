"""
Functions to support GitHub release creation, including tag resolution, commit collection,
and optional integration with Jira. This module coordinates key steps of the release workflow
by interacting with the GitHub API and formatting the final release notes.
"""

import logging
import re

from packaging.version import parse as parse_version

from release_manager.api.decorator import rethrow_as
from release_manager.api.github_client import GitHubClient
from release_manager.api.types import (
    GitHubCommitList,
    GitHubCompareCommitsResponse,
    GitHubRelease,
    GitHubTag,
    GitHubTagList,
)
from release_manager.config.config import Config
from release_manager.core.context import GitHubContext, ReleaseOptions
from release_manager.core.exceptions import (
    APIError,
    APINotFoundError,
    GitHubCommitsFetchError,
    GithubReleaseCreationError,
    GithubReleaseFetchingError,
    GithubReleaseUpdateError,
    GithubTagsFetchError,
    JSONParseError,
)
from release_manager.utils.common import parse_json_as
from release_manager.utils.filtering import extract_version_from_tag, filter_tags_before_head

logger = logging.getLogger(__name__)


@rethrow_as(GithubReleaseCreationError, "GitHub release creation failed", catch=(APIError, JSONParseError))
def create_github_release(github: GitHubContext, release_body: str) -> None:
    """
    Create a new GitHub release with the specified release body content.

    Args:
        github (GitHubContext): The GitHub context containing release metadata and API client.
        release_body (str): The markdown content to use as the release body.

    Raises:
        GithubReleaseCreationError: If the GitHub API responds with an error during release creation.
    """
    head_tag = github.head_tag
    formatted_release_name = github.release_name
    logger.info("Creating GitHub release %s for tag %s.", formatted_release_name, head_tag)
    github.client.create_release(formatted_release_name, head_tag, release_body)


@rethrow_as(GithubTagsFetchError, "Failed to parse GitHub tag data while fetching", catch=(JSONParseError, APIError))
def fetch_prod_tags(github: GitHubContext) -> GitHubTagList:
    """
    Retrieve all GitHub tags matching the 'prod-*' naming pattern, parsed and filtered by version.

    Args:
        github (GitHubContext): The GitHub context used to access the API client.

    Returns:
        GitHubTagList: A list of tags matching the 'prod-*' pattern with parsed version info.

    Raises:
        GithubTagsFetchError: If no valid production tags are found.
    """
    prod_tags: GitHubTagList = []
    page = 1
    pattern = re.compile(r"^prod-(\d+\.\d+(?:\.\d+)?)$")

    while True:
        response = github.client.get_tags(page)
        response_tags = parse_json_as(response, GitHubTagList)
        if not response_tags:
            break

        for tag in response_tags:
            match = pattern.match(tag["name"])
            if match:
                tag["version"] = parse_version(match.group(1))
                prod_tags.append(tag)
        page += 1

    if not prod_tags:
        raise GithubTagsFetchError("No valid 'prod-*' tags found.")
    return prod_tags


def _get_manual_base_tag(base_tag: str) -> GitHubTag:
    """
    Construct a GitHubTag dictionary for a manually provided base tag string.

    Args:
        base_tag (str): The name of the manually provided base tag.

    Returns:
        GitHubTag: A tag dictionary with version information parsed from the name.
    """
    manual_base_tag: GitHubTag = {"name": base_tag, "version": parse_version(extract_version_from_tag(base_tag))}
    return manual_base_tag


def _get_calculated_base_tag(github: GitHubContext) -> GitHubTag:
    """
    Calculate the latest 'prod-*' tag that occurs before the head tag in version order.

    Args:
        github (GitHubContext): The GitHub context with tag and API client information.

    Returns:
        GitHubTag: The highest versioned 'prod-*' tag prior to the head tag.

    Raises:
        GithubTagsFetchError: If tag parsing fails or no qualifying tags are found.
    """
    prod_tags = fetch_prod_tags(github)
    earlier_tags = filter_tags_before_head(prod_tags, github.head_tag)

    calculated_base_tag = max(earlier_tags, key=lambda tag: parse_version(extract_version_from_tag(tag["name"])))
    return calculated_base_tag


def get_base_tag(github: GitHubContext) -> GitHubTag:
    """
    Determine the base tag for the release, either from user input or by calculating the most recent 'prod-*' tag before the head tag.

    This function checks whether a base tag was explicitly provided via the GitHubContext. If not, it computes the appropriate base tag
    based on previous production tags. The function does not mutate the GitHubContext to preserve its integrity as a source of user input.

    Args:
        github (GitHubContext): The GitHub context including head_tag and an optional base_tag.

    Returns:
        GitHubTag: The selected base tag, either user-defined or computed.

    Raises:
        GithubTagsFetchError: If no suitable production tags are found or tag parsing fails.
    """
    base_tag: str | None = github.base_tag

    if base_tag:
        manual_base_tag: GitHubTag = _get_manual_base_tag(base_tag)
        logger.info("Using manually provided base tag: %s", manual_base_tag)
        return manual_base_tag

    logger.info("No base tag provided. Calculating the latest prod-* tag before '%s'.", github.head_tag)

    calculated_base_tag: GitHubTag = _get_calculated_base_tag(github)
    logger.debug("Calculated base tag: '%s'", calculated_base_tag)

    return calculated_base_tag


def setup_github_context(config: Config, options: ReleaseOptions) -> GitHubContext:
    """
    Initialize and return a GitHubContext object configured with the provided configuration and release options.

    This function creates a GitHubClient instance using the repository owner and name specified in the options,
    then constructs a GitHubContext that holds the API client along with the head and base tags for the release process.

    Args:
        config (Config): The configuration object containing authentication and other settings.
        options (ReleaseOptions): The release options including GitHub owner, repository, head tag, and optional base tag.

    Returns:
        GitHubContext: A context object encapsulating the GitHub client and tag information for release operations.

    Notes:
        This function does not perform any network operations; it only prepares the context for subsequent API calls.
    """
    github_context = GitHubContext(
        client=GitHubClient(config, options.github_owner, options.github_repo), head_tag=options.head_tag, base_tag=options.base_tag
    )
    return github_context


@rethrow_as(GitHubCommitsFetchError, "Failed to parse GitHub API response", catch=(JSONParseError, APIError))
def get_commits_between(resolved_base_tag: GitHubTag, github: GitHubContext):
    """
    Retrieve the list of commits between a resolved base tag and the specified head tag.

    Args:
        resolved_base_tag (GitHubTag): The base tag (manually provided or calculated).
        head_tag_name (str): The head tag name to compare against.
        github (GitHubClient): The GitHub API client used to retrieve commit data.

    Returns:
        GitHubCommitList: A list of commits found between the base and head tags.

    Raises:
        GitHubCommitsFetchError: If there is a failure in parsing the GitHub API response.
    """
    base_tag_name: str = resolved_base_tag["name"]

    logger.info("Fetching tags to find the base tag from '%s'", github.head_tag)
    response = parse_json_as(github.client.get_compare_commits(base_tag_name, github.head_tag), GitHubCompareCommitsResponse)
    commits_found = response.get("commits", [])
    logger.info("Number of commits found between base '%s' and head '%s' tags: %d", base_tag_name, github.head_tag, len(commits_found))

    return commits_found


@rethrow_as(GithubReleaseFetchingError, "Failed to check existing GitHub release", catch=(JSONParseError, APIError))
def is_github_release_missing(github: GitHubContext) -> bool:
    """
    Determine if a GitHub release for the specified tag does not exist yet.

    Args:
        github (GitHubContext): The GitHub context containing the client and target release tag.

    Returns:
        bool: True if the release does not exist and should be created; False if it already exists.

    Raises:
        GithubReleaseFetchingError: If an unexpected error occurs while checking for the release.
    """
    head_tag = github.head_tag
    try:
        existing_release = github.client.get_release(head_tag)
        if existing_release.ok:
            return False
    except APINotFoundError:
        logger.info("GitHub release for tag %s not found. Proceeding to create a new one.", head_tag)

    return True


@rethrow_as(GithubReleaseUpdateError, "Failed to publish GitHub release", catch=(APIError, JSONParseError))
def publish_github_release(github_context: GitHubContext) -> None:
    """
    Mark an existing GitHub prerelease as final by updating its status.

    This function fetches the current release data for the head tag and checks if it is marked as a prerelease.
    If so, it updates the release to mark it as a final release (prerelease=False, draft=False).
    If the release is already final, the function logs a warning and does nothing.

    Args:
        github_context (GitHubContext): The GitHub context containing the client and release tag information.

    Raises:
        GithubReleaseUpdateError: If the update operation fails due to API or JSON parsing errors.
    """
    response = github_context.client.get_release(github_context.head_tag)
    release_data: GitHubRelease = parse_json_as(response, GitHubRelease)
    if not release_data["prerelease"]:
        logger.warning("Release is already marked as final. Skipping release update.")
        return
    github_context.client.update_release(release_data["id"], {"prerelease": False, "draft": False})


def prepare_github_release(github_context: GitHubContext, head_tag: str) -> GitHubCommitList:
    """
    Prepare commit data required for creating a GitHub release.

    This function performs several key steps in the release preparation workflow:
    - Checks if a GitHub release for the specified head tag already exists; if so, it logs a warning and returns an empty commit list.
    - Determines the base tag for the release, either from user input or by calculating the latest 'prod-*' tag before the head tag.
    - Fetches the list of commits between the resolved base tag and the head tag.
    - Raises an error if no commits are found in the specified tag range.

    Args:
        github_context (GitHubContext): The context containing GitHub client and tag information.
        head_tag (str): The head tag name for the release.

    Returns:
        GitHubCommitList: A list of commits between the base tag and head tag to be included in the release notes.

    Raises:
        GithubReleaseCreationError: If no commits are found for the release tag range.

    Notes:
        This function is a key part of the release workflow, ensuring that only new commits
        since the base tag are included in the release notes.
    """
    if not is_github_release_missing(github_context):
        logger.warning("GitHub release for tag %s already exists. Skipping creation.", head_tag)
        return []

    base_tag: GitHubTag = get_base_tag(github_context)
    commits: GitHubCommitList = get_commits_between(base_tag, github_context)

    if not commits:
        raise GithubReleaseCreationError("No commits found for release tag range.")

    return commits
