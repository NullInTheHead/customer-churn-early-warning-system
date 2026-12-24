"""Exercise the deployed guest flow in a new cookie jar, using only the stdlib."""

import argparse
import csv
import re
from http.cookiejar import CookieJar
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, build_opener


def run(base):
    browser = build_opener(HTTPCookieProcessor(CookieJar()))
    with browser.open(base + "/healthz/", timeout=90) as health:
        assert b'"ready"' in health.read()
    html = browser.open(base + "/").read().decode()
    assert "Sample data" in html
    detail = browser.open(base + "/visitors/RR-1001/").read().decode()
    csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', detail)[1]
    body = urlencode(
        {"csrfmiddlewaretoken": csrf, "state": "watch", "reason": "absence", "revision": "0"}
    ).encode()
    browser.addheaders = [("Referer", base + "/visitors/RR-1001/")]
    result = browser.open(base + "/visitors/RR-1001/review/", body).read().decode()
    assert "saved as watch" in result
    export = browser.open(base + "/queue.csv?state=watch").read().decode()
    reviews = list(csv.DictReader(export.splitlines()))
    assert len(reviews) == 1 and reviews[0]["reference"] == "RR-1001"
    print("Guest session, review history and filtered export passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    args = parser.parse_args()
    run(args.url.rstrip("/"))
