"""Read dashboard data through the local analytical API."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

import streamlit as st


class APIError(Exception):
    """Provide an actionable service error to the dashboard."""


def _request(
    base: str, path: str, params: dict | None = None, payload: dict | None = None
) -> dict:
    query = (
        "?"
        + urlencode(
            {name: value for name, value in params.items() if value is not None}
        )
        if params
        else ""
    )
    request = Request(
        base + path + query,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=8) as response:
            data = json.load(response)
    except HTTPError as error:
        try:
            detail = json.load(error).get("detail")
        except (ValueError, AttributeError):
            detail = None
        message = detail.get("message") if isinstance(detail, dict) else None
        if isinstance(detail, list):
            message = " ".join(
                issue["msg"]
                for issue in detail
                if isinstance(issue, dict) and "msg" in issue
            )
        raise APIError(
            message or f"The analytics API returned HTTP {error.code}."
        ) from error
    except (URLError, OSError) as error:
        raise APIError(
            "The analytics API is unavailable. Check that the local API service is running."
        ) from error
    except ValueError as error:
        raise APIError("The analytics API returned an unreadable response.") from error
    if not isinstance(data, dict):
        raise APIError("The analytics API returned an unexpected response.")
    return data


@st.cache_data(ttl=30, max_entries=128, show_spinner=False)
def _cached_get(base: str, path: str, params: dict) -> dict:
    return _request(base, path, params)


def get(path: str, **params) -> dict:
    return _cached_get(
        os.getenv("RETAIL_API_URL", "http://127.0.0.1:8000").rstrip("/"), path, params
    )


def post(path: str, payload: dict) -> dict:
    return _request(
        os.getenv("RETAIL_API_URL", "http://127.0.0.1:8000").rstrip("/"),
        path,
        payload=payload,
    )
