from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from riya.tools.definition import Tool


class NetworkTool:
    """
    RIYA built-in network capability.

    Provides controlled HTTP/HTTPS requests.
    """

    def get(
        self,
        url: str,
        timeout: float = 10.0,
    ) -> dict:
        """
        Perform an HTTP GET request.
        """

        self._validate_url(url)
        self._validate_timeout(timeout)

        request = Request(
            url,
            method="GET",
            headers={
                "User-Agent": "RIYA/1.0",
            },
        )

        try:
            with urlopen(
                request,
                timeout=timeout,
            ) as response:
                body = response.read()

                return {
                    "url": url,
                    "status": response.status,
                    "headers": dict(response.headers),
                    "body": body.decode(
                        "utf-8",
                        errors="replace",
                    ),
                }

        except HTTPError as error:
            body = error.read().decode(
                "utf-8",
                errors="replace",
            )

            return {
                "url": url,
                "status": error.code,
                "headers": dict(error.headers),
                "body": body,
            }

        except URLError as error:
            raise ConnectionError(
                f"Network request failed: {error.reason}"
            ) from error

    def head(
        self,
        url: str,
        timeout: float = 10.0,
    ) -> dict:
        """
        Perform an HTTP HEAD request.
        """

        self._validate_url(url)
        self._validate_timeout(timeout)

        request = Request(
            url,
            method="HEAD",
            headers={
                "User-Agent": "RIYA/1.0",
            },
        )

        try:
            with urlopen(
                request,
                timeout=timeout,
            ) as response:
                return {
                    "url": url,
                    "status": response.status,
                    "headers": dict(response.headers),
                }

        except HTTPError as error:
            return {
                "url": url,
                "status": error.code,
                "headers": dict(error.headers),
            }

        except URLError as error:
            raise ConnectionError(
                f"Network request failed: {error.reason}"
            ) from error

    @staticmethod
    def _validate_url(url: str) -> None:
        if not isinstance(url, str):
            raise TypeError(
                "url must be a string."
            )

        url = url.strip()

        if not url:
            raise ValueError(
                "url cannot be empty."
            )

        if not (
            url.startswith("http://")
            or url.startswith("https://")
        ):
            raise ValueError(
                "Only HTTP and HTTPS URLs are supported."
            )

    @staticmethod
    def _validate_timeout(timeout: float) -> None:
        if isinstance(timeout, bool):
            raise ValueError(
                "timeout must be a positive number."
            )

        if not isinstance(
            timeout,
            (int, float),
        ):
            raise ValueError(
                "timeout must be a positive number."
            )

        if timeout <= 0:
            raise ValueError(
                "timeout must be greater than zero."
            )


def create_network_tools() -> list[Tool]:
    """
    Create the RIYA network tools.
    """

    network = NetworkTool()

    return [
        Tool(
            name="network.get",
            description="Perform an HTTP GET request.",
            handler=network.get,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "network",
                "tags": [
                    "builtin",
                    "network",
                    "http",
                ],
                "capabilities": [
                    "network",
                    "read",
                ],
                "input_description": (
                    "HTTP or HTTPS URL and optional timeout."
                ),
                "output_description": (
                    "HTTP status, headers and response body."
                ),
                "risk": "moderate",
            },
        ),
        Tool(
            name="network.head",
            description="Perform an HTTP HEAD request.",
            handler=network.head,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "network",
                "tags": [
                    "builtin",
                    "network",
                    "http",
                ],
                "capabilities": [
                    "network",
                    "read",
                ],
                "input_description": (
                    "HTTP or HTTPS URL and optional timeout."
                ),
                "output_description": (
                    "HTTP status and response headers."
                ),
                "risk": "moderate",
            },
        ),
    ]
