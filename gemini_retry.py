
import time
import random
import socket
import urllib.request
import urllib.error

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime


RETRYABLE_HTTP_CODES = {
    429,
    500,
    502,
    503,
    504
}

MAX_ATTEMPTS = 4

BASE_DELAY = 10

MAX_DELAY = 60

REQUEST_TIMEOUT = 45

MAX_TOTAL_SECONDS = 240


def retry_after_seconds(headers):

    if not headers:
        return None

    value = headers.get("Retry-After")

    if not value:
        return None

    try:

        return max(
            0,
            float(value)
        )

    except (ValueError, TypeError):

        pass

    try:

        retry_date = parsedate_to_datetime(
            value
        )

        if retry_date.tzinfo is None:

            retry_date = retry_date.replace(
                tzinfo=timezone.utc
            )

        now = datetime.now(timezone.utc)

        return max(
            0,
            (retry_date - now).total_seconds()
        )

    except (ValueError, TypeError, OverflowError):

        return None


def calculate_delay(attempt, headers=None):

    delay = min(
        BASE_DELAY * (2 ** (attempt - 1)),
        MAX_DELAY
    )

    jitter = random.uniform(0, 2)

    delay = min(
        delay + jitter,
        MAX_DELAY
    )

    server_delay = retry_after_seconds(
        headers
    )

    if server_delay is not None:

        delay = max(
            delay,
            server_delay
        )

    return delay


def urlopen_with_retry(
    request,
    timeout=REQUEST_TIMEOUT
):

    started = time.monotonic()

    for attempt in range(
        1,
        MAX_ATTEMPTS + 1
    ):

        elapsed = time.monotonic() - started

        remaining = (
            MAX_TOTAL_SECONDS - elapsed
        )

        if remaining <= 0:

            raise TimeoutError(
                "Gemini retry time limit reached"
            )

        current_timeout = min(
            timeout,
            REQUEST_TIMEOUT,
            remaining
        )

        try:

            print(
                f"Gemini API attempt "
                f"{attempt}/{MAX_ATTEMPTS}",
                flush=True
            )

            response = urllib.request.urlopen(
                request,
                timeout=current_timeout
            )

            print(
                "Gemini API connection successful",
                flush=True
            )

            return response

        except urllib.error.HTTPError as error:

            status = error.code

            print(
                f"Gemini HTTP status: {status}",
                flush=True
            )

            if status not in RETRYABLE_HTTP_CODES:

                print(
                    "Non-retryable API error",
                    flush=True
                )

                error.close()

                raise

            if attempt >= MAX_ATTEMPTS:

                print(
                    "Maximum Gemini attempts reached",
                    flush=True
                )

                error.close()

                raise

            delay = calculate_delay(
                attempt,
                error.headers
            )

            remaining = (
                MAX_TOTAL_SECONDS
                - (time.monotonic() - started)
            )

            if (
                delay > MAX_DELAY
                or delay >= remaining
            ):

                print(
                    "Retry delay exceeds allowed budget",
                    flush=True
                )

                error.close()

                raise

            error.close()

            print(
                f"Temporary Gemini error. "
                f"Retrying in {delay:.1f} seconds.",
                flush=True
            )

            time.sleep(delay)

        except (
            urllib.error.URLError,
            TimeoutError,
            socket.timeout,
            ConnectionError
        ) as error:

            print(
                "Gemini network error:",
                type(error).__name__,
                flush=True
            )

            if attempt >= MAX_ATTEMPTS:

                raise

            delay = calculate_delay(
                attempt
            )

            remaining = (
                MAX_TOTAL_SECONDS
                - (time.monotonic() - started)
            )

            if delay >= remaining:

                raise

            print(
                f"Retrying network request "
                f"in {delay:.1f} seconds.",
                flush=True
            )

            time.sleep(delay)

    raise RuntimeError(
        "Gemini retry attempts exhausted"
    )

