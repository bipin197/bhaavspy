"""Shared HTTP session: retries with backoff, and separate connect/read timeouts."""
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# (connect timeout, read timeout) in seconds. Government APIs can be slow,
# so some requests stall and never answer; a short read timeout plus retries
# recovers from those much faster than one long wait.
TIMEOUT = (10, 20)


def make_session(user_agent="Mozilla/5.0 BhaavSpy/1.0 (hobby project)"):
    retry = Retry(
        total=3,                       # up to 3 retries on timeouts / connection errors
        backoff_factor=2,              # waits 0s, 4s, 8s between attempts
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers["User-Agent"] = user_agent
    return session
