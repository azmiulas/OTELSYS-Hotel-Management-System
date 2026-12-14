import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def main():
    url = os.environ.get("OTELSYS_REFRESH_URL", "").strip()
    token = os.environ.get("OTELSYS_REFRESH_TOKEN", "").strip()
    if not url.startswith("https://") or not token:
        raise SystemExit("OTELSYS_REFRESH_URL and OTELSYS_REFRESH_TOKEN are required.")

    request = Request(
        url,
        data=b"",
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            payload = response.read(16385)
            if len(payload) > 16384:
                raise SystemExit("TCMB refresh response exceeded the expected size.")
            print(payload.decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError) as error:
        print(f"TCMB refresh failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
