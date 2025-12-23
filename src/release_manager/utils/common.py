import json
import logging
from typing import Type, TypeVar, cast

import requests

from release_manager.core.exceptions import JSONParseError

logger = logging.getLogger(__name__)

T = TypeVar("T")


def parse_json_as(response: requests.Response, typ: Type[T]) -> T:  # pylint: disable=unused-argument
    """
    Parse the response body as JSON and cast it to the specified TypedDict type for IDE autocomplete.

    Args:
        response (requests.Response): The HTTP response object to parse.
        typ (Type[T]): The TypedDict class to cast the parsed JSON to.

    Returns:
        T: Parsed JSON object cast to the specified TypedDict type.

    Raises:
        JSONParseError: If the response body cannot be parsed as valid JSON.
    """

    try:
        data = json.loads(response.text)
        return cast(T, data)
    except ValueError as ve:
        raise JSONParseError(f"Invalid JSON in response: {ve}") from ve
