"""
Jira release integration logic for managing versions and issue associations.

This module processes Jira versions based on GitHub commits, extracts referenced
issue keys, creates or verifies release versions, updates Jira issues accordingly,
and fetches issues linked to a version for release reporting.
"""

import logging
import time
from datetime import datetime, timedelta, timezone
from time import perf_counter
from typing import Any, List, get_type_hints

from release_manager.api.decorator import rethrow_as
from release_manager.api.jira_client import JiraClient
from release_manager.api.jira_webhooks import JiraWebhooksClient
from release_manager.api.types import GitHubCommitList, GitHubRelease, JiraADFDoc, JiraIssue, JiraIssueFields, JiraReleaseVersionData, JSONDict
from release_manager.config.config import Config
from release_manager.core.context import GitHubContext, JiraContext
from release_manager.core.exceptions import (
    APIError,
    JiraAddCommentToIssueError,
    JiraReleaseCreationError,
    JiraSearchError,
    JiraVersionsFetchError,
    JiraVersionsUpdateError,
    JiraWebhookError,
    JSONParseError,
)
from release_manager.utils.common import parse_json_as
from release_manager.utils.filtering import filter_commits_by_jira_key
from release_manager.utils.formatting import (
    build_jira_release_version_name,
    format_finalize_comment,
    format_prepare_comment,
    generate_jira_release_description,
)

logger = logging.getLogger(__name__)


def now_plus_days(days_ahead: int = 0) -> datetime:
    """
    Returns a release date in datetime format, N days ahead of the current UTC date.

    Args:
        days_ahead (int): Number of days ahead of today (default: 0).

    Returns:
        datetime: The computed future date and time in UTC.
    """
    future_date = datetime.now(timezone.utc) + timedelta(days=days_ahead)
    return future_date


@rethrow_as(JiraReleaseCreationError, "Failed to create Jira release", catch=(JSONParseError, APIError))
def create_jira_version(commits_with_key: List[JiraIssue], jira: JiraContext) -> int:
    """
    Create a new Jira version and associate the referenced Jira issues with it.

    This function creates a new Jira version (release) using the provided context's
    release name and a generated description. The version is created with a due date
    set to 7 days from now. The function returns the ID of the newly created version.

    Args:
        commits_with_key (List[JiraIssue]): List of Jira issue objects referenced in GitHub commits.
        jira (JiraContext): Context object containing release metadata and Jira client.

    Returns:
        int: The ID of the created Jira version.

    Raises:
        JiraReleaseCreationError: If the Jira version creation fails, the response cannot be parsed,
            or the returned ID is missing or invalid.
    """
    version_name: str = jira.release_name
    logger.info("Starting Jira version creation process for version: %s", version_name)

    description: str = generate_jira_release_description(commits_with_key)
    response = jira.client.create_version(version_name, description, now_plus_days(7))

    json_response = parse_json_as(response, GitHubRelease)
    id_raw = json_response.get("id")
    if not isinstance(id_raw, str) or not id_raw.isdigit():
        raise JiraReleaseCreationError("Created Jira version ID not found or invalid in response.")
    new_version_id = int(id_raw)
    logger.info("Created new Jira release name: '%s' id: '%s'.", version_name, new_version_id)
    return new_version_id


def add_version_and_comment_on_issues(commits_with_key: List[JiraIssue], jira: JiraContext) -> int:
    """
    Add the specified Jira version to all Jira issues referenced in the commits.

    Updates each Jira issue to associate it with the Jira release version
    and adds a standard comment describing the update.

    Args:
        commits_with_key (List[JiraIssue]): Set of Jira issue keys to update.
        jira (JiraContext): The release context containing the Jira client.

    Returns:
        int: The count of issues successfully updated.

    Raises:
        JiraBatchUpdateError: If an unexpected error occurs during processing.
    """
    start_time = perf_counter()
    errors: List[str] = []
    success_count = 0
    release_name = jira.release_name
    logger.info("Beginning update of %d Jira issues with fixVersion and comments.", len(commits_with_key))

    for issue in commits_with_key:
        issue_key = issue["key"]

        logger.debug("Updating fixVersion for issue %s", issue_key)
        update_response = jira.client.add_version_to_issue(release_name, issue_key)
        if not update_response.ok:
            error = f"Issue {issue_key}: Failed to update version - {update_response.status_code} {update_response.text}"
            logger.warning(error)
            errors.append(error)
            continue

        response_ok = add_jira_comment(jira.client, issue_key, format_prepare_comment(release_name))
        if not response_ok:
            error = f"Issue {issue_key}: Failed to add comment"
            errors.append(error)
            continue

        success_count += 1
        logger.debug("Successfully updated issue %s", issue_key)

    elapsed_time = perf_counter() - start_time
    logger.info("Finished processing Jira issues in %.2f seconds", elapsed_time)
    logger.info("Total issues processed: %d, successful: %d, failed: %d", len(commits_with_key), success_count, len(errors))

    if errors:
        logger.warning("Some Jira issue updates failed:\n%s", "\n".join(errors))

    return success_count


def _get_jira_fields_from_typeddict(typed_dict_class: type) -> List[str]:
    """
    Extract the field names from a TypedDict class.

    Args:
        typed_dict_class (type): The TypedDict class to inspect.

    Returns:
        List[str]: List of field names defined in the TypedDict.
    """
    return list(get_type_hints(typed_dict_class).keys())


@rethrow_as(JiraSearchError, "Failed to fetch Jira issues for release", catch=(JSONParseError, APIError))
def query_for_issues(jira: JiraClient, jql: str, fields: List[str] | None = None) -> List[JiraIssue]:
    """
    Fetch Jira issues matching a JQL query, optionally returning only specified fields.

    Args:
        jira (JiraClient): The Jira client used for API calls.
        jql (str): The JQL (Jira Query Language) query string to execute.
        fields (List[str] | None): Optional list of fields to include in the response.
            If None, uses all fields defined in JiraIssueFields.

    Returns:
        List[JiraIssue]: List of Jira issues (as dictionaries) matching the query.

    Raises:
        JiraSearchError: If the Jira API response cannot be parsed, or if the
            expected "issues" field is missing from the response.
    """
    logger.info("Fetching Jira issues based on JQL query.")
    logger.debug("JQL query: %s", jql)
    field_list = fields or _get_jira_fields_from_typeddict(JiraIssueFields)
    logger.debug("Using the following fields in response: %s", field_list)
    jira_search_response = jira.search(jql, fields=field_list)
    search_result_json = parse_json_as(jira_search_response, JSONDict)

    if "issues" not in search_result_json:
        raise JiraSearchError(f"Unexpected Jira response format for JQL: {jql}")

    return search_result_json["issues"]


@rethrow_as(JiraVersionsFetchError, "Failed to fetch Jira versions", catch=(JSONParseError, APIError))
def get_jira_version(jira_context: JiraContext) -> int | None:
    """
    Retrieve the Jira version ID for the current release name, if it exists.

    This function fetches all versions from the Jira project and searches for a version
    whose name matches the release name in the provided context. If found, returns the version ID.

    Args:
        jira_context (JiraContext): Jira context containing the release name and Jira client.

    Returns:
        int | None: The version ID as an integer if found, otherwise None.

    Raises:
        JiraVersionsFetchError: If the Jira versions cannot be fetched or parsed.
    """
    jira_versions_json = parse_json_as(jira_context.client.get_versions(), List[GitHubRelease])
    logger.info("Fetched Jira versions successfully.")
    logger.debug("Total versions returned: %d", len(jira_versions_json))
    release_name = jira_context.release_name
    logger.debug("Looking up Jira release version ID for release name: %s", release_name)
    existing_version = next((v for v in jira_versions_json if v.get("name") == release_name), None)
    if existing_version:
        logger.debug("Matching Jira version found: %s", existing_version)
        return existing_version.get("id")
    logger.debug("No matching Jira version found for release name: %s", release_name)
    return None


def setup_jira_context(config: Config, github_context: GitHubContext) -> JiraContext:
    """
    Initialize Jira context and ensure the Jira release version exists or is created.

    Args:
        config (Config): The configuration object containing Jira settings.
        github_context (GitHubContext): The GitHub context with repository and tag information.

    Returns:
        JiraContext: The Jira context object with client, project key, and release name initialized.
    """
    jira_context = JiraContext(
        client=JiraClient(config),
        project_key=config.jira_api_project_key,
        release_name=build_jira_release_version_name(github_context.client.repo_name, github_context.head_tag),
    )

    return jira_context


def fetch_issues_from_commits(commits: GitHubCommitList, project_key: str, client: JiraClient) -> List[JiraIssue]:
    """
    Fetch Jira issues referenced in a list of GitHub commits.

    Args:
        commits (GitHubCommitList): List of GitHub commit objects.
        project_key (str): The Jira project key to filter issue keys.
        client (JiraClient): Jira API client for fetching issues.

    Returns:
        List[JiraIssue]: List of Jira issues referenced in the commits.
    """
    issue_keys = filter_commits_by_jira_key(commits, project_key)
    field_list = _get_jira_fields_from_typeddict(JiraIssueFields)

    return [parse_json_as(client.get_issue(key, field_list), JiraIssue) for key in sorted(issue_keys)]


def jira_version_exists(jira_context: JiraContext) -> int | None:
    """
    Check if a Jira version with the current release name exists.

    Args:
        jira_context (JiraContext): The Jira context containing release name and API client.

    Returns:
        int | None: The version ID if it exists, otherwise None.
    """
    version_id = get_jira_version(jira_context)
    if version_id:
        logger.warning("Jira release '%s' already exists with id %s. Skipping creation.", jira_context.release_name, version_id)
    return version_id


def fetch_jira_release_version(commits: GitHubCommitList, jira_context: JiraContext) -> tuple[int, List[JiraIssue]]:
    """
    Create a new Jira version for the release and fetch all referenced issues.

    Args:
        commits (GitHubCommitList): List of GitHub commits.
        jira_context (JiraContext): Jira context for release info and API client.

    Returns:
        tuple[int, List[JiraIssue]]: The created Jira version ID and the list of issues referenced.
    """
    release_issues = fetch_issues_from_commits(commits, jira_context.project_key, jira_context.client)

    version_id = create_jira_version(release_issues, jira_context)
    logger.info("Jira version processing completed: version_created=%s", version_id)
    return version_id, release_issues


def prepare_jira_release(jira_context: JiraContext) -> tuple[int | None, List[JiraIssue]]:
    """
    Check if a Jira version for the release exists and fetch its issues if so.

    Args:
        jira_context (JiraContext): Jira context with release name and API client.

    Returns:
        tuple[int | None, List[JiraIssue]]: Tuple of (version_id if exists, list of release issues),
            or (None, []) if the version does not exist.
    """
    version_id = jira_version_exists(jira_context)
    if version_id:
        return version_id, get_issues_for_release_version(jira_context.client, jira_context.release_name)
    return None, []


def get_issues_for_release_version(jira: JiraClient, release_name: str) -> List[JiraIssue]:
    """
    Fetch all Jira issues associated with a specific release version name.

    Args:
        jira_context (JiraContext): Jira context with API client.
        release_name (str): The release version name to query.

    Returns:
        List[JiraIssue]: List of Jira issues associated with the release version.
    """
    jql = f'fixVersion = "{release_name}" ORDER BY key ASC'
    return query_for_issues(jira, jql)


def collect_jira_release_metadata(
    enable_jira: bool, jira_context: JiraContext | None, release_issues: List[JiraIssue], jira_version_id: int | None
) -> JiraReleaseVersionData:
    """
    Collect Jira release metadata for reporting or output.

    Args:
        enable_jira (bool): Whether Jira integration is enabled.
        jira_context (JiraContext | None): Jira context, or None if Jira is disabled.
        release_issues (List[JiraIssue]): List of Jira issues for the release.
        jira_version_id (int | None): The Jira version ID for the release.

    Returns:
        JiraReleaseVersionData: Data structure containing issues, base URL, project key, and version ID.
    """
    if not enable_jira or jira_context is None:
        logger.info("Jira integration disabled (--enable_jira was not set) or Jira configuration is missing. Skipping Jira release creation.")
        return JiraReleaseVersionData([], None, None, None)

    return JiraReleaseVersionData(
        issues=release_issues, base_url=jira_context.client.base_url, project_key=jira_context.client.project_key, version=jira_version_id
    )


def categorize_and_comment_on_issues(
    jira: JiraClient, issues: List[JiraIssue], jira_commit_message: JiraADFDoc
) -> tuple[List[JiraIssue], List[JiraIssue]]:
    """
    Categorize Jira issues as resolved or unresolved and add a comment to resolved issues.

    Args:
        jira (JiraClient): Jira API client.
        issues (List[JiraIssue]): List of Jira issues to categorize.
        jira_commit_message (str): Comment message to add to resolved issues.

    Returns:
        tuple[List[JiraIssue], List[JiraIssue]]: Tuple of (resolved_issues, unresolved_issues).
    """
    resolved: List[JiraIssue] = []
    unresolved: List[JiraIssue] = []

    for issue in issues:
        issue_key = issue["key"]
        issue_summary = issue["fields"]["summary"]
        if issue["fields"]["resolution"] is None:
            logger.warning("Unresolved issue: %s - %s", issue_key, issue_summary)
            unresolved.append(issue)
        else:
            logger.info("Resolved issue: %s - %s", issue_key, issue_summary)
            resolved.append(issue)
            add_jira_comment(jira, issue_key, jira_commit_message)

    return resolved, unresolved


@rethrow_as(JiraVersionsUpdateError, "Cannot get Jira version", catch=(APIError,))
def mark_jira_version_released(jira_context: JiraContext, jira_release_name: str) -> None:
    """
    Mark the Jira version associated with the current release as "released".

    This function retrieves the Jira version ID for the given release name and marks
    the version as released using the Jira API. If the version does not exist,
    an exception is raised.

    Args:
        jira_context (JiraContext): Jira context with client and release name.
        jira_release_name (str): The name of the Jira release version to mark as released.

    Returns:
        None

    Raises:
        JiraVersionsUpdateError: If the Jira version does not exist or the API call fails.
    """
    logger.info("All Jira release issues are resolved.")
    jira_version_id: int | None = get_jira_version(jira_context)
    if jira_version_id:
        logger.info("Jira version ID %s found. Marking release as 'released'.", jira_version_id)
        jira_context.client.mark_version_as_released(jira_version_id)
    else:
        raise JiraVersionsUpdateError(f"No Jira release version found for release '{jira_release_name}'. Release cannot be marked as 'released'.")


@rethrow_as(JiraWebhookError, "Jira WebHook API call failed", catch=(APIError,))
def perform_jira_webhook(config: Config, jira_context: JiraContext) -> Any:
    """
    Trigger the Jira webhook to resolve issues for the current release, and wait for completion.

    This function calls the Jira webhook API to resolve issues associated with the release name,
    then polls Jira until all issues for the release are resolved or a timeout occurs.

    Args:
        config (Config): Configuration object containing Jira webhook settings.
        jira_context (JiraContext): Jira context with release name and client.

    Returns:
        List[JiraIssue]: List of updated Jira issues for the release after webhook processing.

    Raises:
        JiraWebhookError: If the webhook call or subsequent polling fails due to API errors.
    """
    webhook_client = JiraWebhooksClient(config)
    json_payload = {"fixVersion": jira_context.release_name}
    webhook_client.send_request(json_payload)
    # Since Jira webhooks lacks on proper response and error handling we need to use the API to confirm that webhook processing was successful
    updated_issues = webhook_client.wait_for_webhook_completion(
        # Define fetch function with no arguments by wrapping the function call in a lambda
        fetch_fn=lambda: get_issues_for_release_version(jira_context.client, jira_context.release_name),
        # Define condition function to check all issues are resolved
        condition_fn=lambda issues: all(issue["fields"]["resolution"] for issue in issues),
    )

    return updated_issues


def finalize_jira_release(config: Config, github_context: GitHubContext) -> None:
    """
    Finalize a Jira release by resolving issues and marking the version as released if all are resolved.

    Args:
        config (Config): The configuration object containing Jira settings.
        github_context (GitHubContext): The GitHub context for repository and tag information.

    Returns:
        None

    Raises:
        JiraVersionsUpdateError: If unable to mark the Jira version as released.
    """
    jira_context = setup_jira_context(config, github_context)
    jira_release_name = jira_context.release_name

    release_issues = perform_jira_webhook(config, jira_context)
    jira_commit_message = format_finalize_comment(jira_context.release_name)

    _, unresolved = categorize_and_comment_on_issues(jira_context.client, release_issues, jira_commit_message)

    if unresolved:
        logger.warning(
            "Some issues linked to the Jira release are still unresolved. "
            "This prevents the release version from being marked as ‘released’. "
            "Please update the status of these issues manually before the next run, "
            "or configure a Jira automation via webhook to handle this step automatically."
        )
    else:
        mark_jira_version_released(jira_context, jira_release_name)


def wait_for_jira_webhook_completion(jira_context: JiraContext, release_name: str, timeout: int = 30, poll_interval: int = 2) -> List[JiraIssue]:
    """
    Poll Jira until all issues for the release have a resolution
    or until the timeout is reached.

    Args:
        jira_context (JiraContext): Jira context with client and release info.
        release_name (str): The Jira release name.
        timeout (int): Max time to wait in seconds.
        poll_interval (int): Time to wait between polls in seconds.

    Returns:
        List[JiraIssue]: Latest list of issues for the release.
    """
    start = time.time()
    while time.time() - start < timeout:
        issues = get_issues_for_release_version(jira_context.client, release_name)
        if all(issue["fields"]["resolution"] is not None for issue in issues):
            logger.info("All issues have resolutions. Webhook processing complete.")
            return issues

        logger.debug("Waiting for Jira webhook processing... unresolved issues remain.")
        time.sleep(poll_interval)

    logger.warning("Timed out waiting for Jira webhook to complete processing.")
    return get_issues_for_release_version(jira_context.client, release_name)


@rethrow_as(JiraAddCommentToIssueError, "Failed to add comment to an Jira issue", catch=(APIError,))
def add_jira_comment(jira: JiraClient, issue_key: str, comment: JiraADFDoc) -> bool:
    """
    Add a comment to a Jira issue.

    This function posts a comment to the specified Jira issue using the Jira API client.
    If the API call fails, a warning is logged and False is returned.

    Args:
        jira (JiraClient): Jira API client used to perform the comment operation.
        issue_key (str): The key of the Jira issue to which the comment will be added.
        comment (Dict[str, Any]): The content of the comment to add to the issue.

    Returns:
        bool: True if the comment was successfully added; False if the API call failed.

    Raises:
        JiraAddCommentToIssueError: If there is an error communicating with the Jira API.
    """
    comment_response = jira.add_comment_to_issue(comment, issue_key)
    if not comment_response.ok:
        logger.warning("Issue %s: Failed to add comment - %s %s", issue_key, comment_response.status_code, comment_response.text)
        return False
    return True


def create_jira_release(jira_context: JiraContext, commits: GitHubCommitList) -> tuple[int, List[JiraIssue]]:
    """
    Create a Jira release version and associate relevant issues with it.

    Args:
        jira_context (JiraContext): Jira context with release name and API client.
        commits (GitHubCommitList): List of GitHub commits to extract issue keys from.

    Returns:
        tuple[int, List[JiraIssue]]: Tuple containing version ID and list of associated issues.
    """
    jira_version_id, release_issues = prepare_jira_release(jira_context)
    if not jira_version_id:
        jira_version_id, release_issues = fetch_jira_release_version(commits, jira_context)
        add_version_and_comment_on_issues(release_issues, jira_context)
        logger.info("Jira issues_updated=%d with version_created=%s and ", release_issues, jira_version_id)

    return jira_version_id, release_issues


def handle_jira_release(enable_jira: bool, config: Config, github_context: GitHubContext, commits: GitHubCommitList) -> JiraReleaseVersionData:
    """
    Main entry point for handling Jira release processing.

    Args:
        enable_jira (bool): Whether Jira integration is enabled.
        config (Config): Configuration object with Jira settings.
        github_context (GitHubContext): GitHub context with repo and tag info.
        commits (GitHubCommitList): List of GitHub commits.

    Returns:
        JiraReleaseVersionData: Data structure with Jira release metadata for reporting/output.
    """
    if not enable_jira:
        return JiraReleaseVersionData([], None, None, None)

    jira_context = setup_jira_context(config, github_context)
    jira_version_id, release_issues = create_jira_release(jira_context, commits)

    return collect_jira_release_metadata(
        enable_jira=True,
        jira_context=jira_context,
        release_issues=release_issues,
        jira_version_id=jira_version_id,
    )
