import json
import urllib.request
import urllib.error


DEFAULT_TIMEOUT = 15


# ============================================================
# Helpers
# ============================================================

def request(
    method,
    url,
    data=None,
    headers=None,
    timeout=DEFAULT_TIMEOUT,
):
    try:
        request_headers = {
            "User-Agent": "JARVIS/1.0",
        }

        if headers:
            request_headers.update(headers)

        body = None

        if data is not None:

            if isinstance(data, (dict, list)):
                body = json.dumps(data).encode("utf-8")

                request_headers.setdefault(
                    "Content-Type",
                    "application/json",
                )

            else:
                body = str(data).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=body,
            headers=request_headers,
            method=method,
        )

        with urllib.request.urlopen(
            req,
            timeout=timeout,
        ) as response:

            content = response.read()

            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError:
                text = content.decode(
                    "utf-8",
                    errors="replace",
                )

            return True, (
                f"HTTP {response.status}\n"
                f"Content-Type: "
                f"{response.headers.get('Content-Type', '')}\n\n"
                f"{text}"
            )

    except urllib.error.HTTPError as e:

        try:
            body = e.read().decode(
                "utf-8",
                errors="replace",
            )
        except Exception:
            body = ""

        return False, (
            f"HTTP {e.code}: {e.reason}\n"
            f"{body}"
        )

    except urllib.error.URLError as e:

        return False, f"Connection error: {e.reason}"

    except TimeoutError:

        return False, "Request timed out."

    except Exception as e:

        return False, f"HTTP error: {e}"


# ============================================================
# GET
# ============================================================

def get(url):
    return request(
        "GET",
        url,
    )


# ============================================================
# HEAD
# ============================================================

def head(url):
    return request(
        "HEAD",
        url,
    )


# ============================================================
# POST
# ============================================================

def post(url, data):
    return request(
        "POST",
        url,
        data=data,
    )


# ============================================================
# PUT
# ============================================================

def put(url, data):
    return request(
        "PUT",
        url,
        data=data,
    )


# ============================================================
# DELETE
# ============================================================

def delete(url):
    return request(
        "DELETE",
        url,
    )


# ============================================================
# Download
# ============================================================

def download(url, output):
    try:

        request_headers = {
            "User-Agent": "JARVIS/1.0",
        }

        req = urllib.request.Request(
            url,
            headers=request_headers,
        )

        with urllib.request.urlopen(
            req,
            timeout=DEFAULT_TIMEOUT,
        ) as response:

            with open(output, "wb") as file:
                file.write(response.read())

        return True, f"Downloaded: {output}"

    except urllib.error.HTTPError as e:

        return False, (
            f"HTTP {e.code}: {e.reason}"
        )

    except urllib.error.URLError as e:

        return False, (
            f"Connection error: {e.reason}"
        )

    except Exception as e:

        return False, f"Download error: {e}"