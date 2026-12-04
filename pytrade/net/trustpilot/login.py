import logging
import random
import re
import string
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

from bs4 import BeautifulSoup
from pytrade.net.microsoft.outlook import get_access_token, get_emails
from pytrade.net.webdriver import (element_exists, get_cdp_response_body,
                                   listen_network_events, pop_network_events)
from pytrade.utils.time import sleep

logger = logging.getLogger(__name__)

BASE_URL = "https://uk.trustpilot.com"

# OneTrust's consent banner, shown on first visit
ACCEPT_COOKIES = "#onetrust-accept-btn-handler"

# also matches a forwarding service's rewrite of the sender, e.g. SimpleLogin's
# noreply_notifications_at_trustpilot_com_xxxx@simplelogin.co
SENDER_DOMAIN = re.compile(r"trustpilot[._]com")

LOGIN_PATH = "/users/connect"

# the login page's "Continue with email", which shows the email field, the field,
# and the button that submits it
REVEAL_EMAIL = "button[name='reveal-email-flow']"
EMAIL_INPUT = "#email-lookup"
EMAIL_SUBMIT = "button[name='email-lookup']"

# what submitting the email calls; a 400 here, with e.g. "12503: Invalid
# reCAPTCHA", is Trustpilot rejecting the browser rather than the email
EMAIL_LOOKUP_PATH = "/api/auth/email/exists"

CODE_INPUT = "#verification-code-input"

# the sign up form's name field, which is publicly visible
NAME_INPUT = "#signup-name-input"
SIGNUP_SUBMIT = "button[name='signup']"


class LoginRejectedError(RuntimeError):
    """Raised when Trustpilot keeps rejecting a login, e.g. on its reCAPTCHA's score."""


def accept_cookies(sb, timeout: int = 10) -> None:
    """Accepts the cookies banner, if it's showing."""
    if element_exists(sb, ACCEPT_COOKIES, timeout=timeout):
        logger.info("Accepting cookies")
        sb.click(ACCEPT_COOKIES)
    else:
        logger.info("Cookies banner not found")


def extract_verification_code(html: str) -> Optional[str]:
    """The verification code in a login email's HTML, or None."""
    soup = BeautifulSoup(html, "html.parser")
    # Outlook prefixes the email's classes with x_
    span = soup.select_one("span.verification-code, span.x_verification-code")
    return span.get_text(strip=True) if span else None


def get_login_code(ms_mailbox: str, ms_client_id: str, ms_authority: str,
                   ms_secret: str, timeout: int, poll_interval: int = 5,
                   after: Optional[datetime] = None, to: Optional[str] = None) -> str:
    """
    Waits for Trustpilot's login email in ms_mailbox, and returns its code. to, if
    given, is the address it must have been sent to -- e.g. a plus address of
    ms_mailbox, which other accounts' login emails arrive in too.
    """
    token = get_access_token(ms_client_id, ms_authority, ms_secret)
    start_time = time.time()
    logger.info("Waiting for Trustpilot login email...")
    while time.time() - start_time < timeout:
        for email in get_emails(ms_mailbox, token, start_time=after):
            sender = email["sender"]["emailAddress"]["address"].lower()
            recipients = [r["emailAddress"]["address"].lower() for r in email["toRecipients"]]
            if SENDER_DOMAIN.search(sender) and (to is None or to.lower() in recipients):
                code = extract_verification_code(email["body"]["content"])
                if code:
                    return code
        time.sleep(poll_interval)
    raise TimeoutError("Timed out waiting for Trustpilot login email")


def _get_email_lookup_error(sb, events: List[Dict]) -> Optional[str]:
    """
    The body of a failed email lookup among the network events, e.g.
    {"isSuccess":false,"failureMessage":"12503: Invalid reCAPTCHA",...}, or None if
    there's none.
    """
    for event in get_fetch_xhr_responses_matching(events, re.escape(EMAIL_LOOKUP_PATH)):
        if event["params"]["response"]["status"] != 200:
            return get_cdp_response_body(sb, event["params"]["requestId"])
    return None


def submit_email(sb, timeout: int = 30) -> bool:
    """
    Submits the email entered, returning True once Trustpilot moves on to the code
    or sign up form, or False if it rejects the lookup -- as its reCAPTCHA does a
    browser it scores as a bot.
    """
    with listen_network_events(sb) as events:
        sb.click(EMAIL_SUBMIT)
        start_time = time.time()
        while time.time() - start_time < timeout:
            # an email without an account gets a sign up form instead, asking for a
            # name, before the code's sent
            if sb.cdp.is_element_present(f"{CODE_INPUT}, {NAME_INPUT}"):
                return True
            error = _get_email_lookup_error(sb, pop_network_events(events))
            if error is not None:
                logger.warning(f"Email lookup rejected: {error}")
                return False
            time.sleep(1)
    raise TimeoutError("Timed out waiting for the code or sign up form")


def enter_email(sb, email: str, max_tries: int = 1,
                pause: tuple = (2, 5), retry_delay: tuple = (10, 20)) -> None:
    """
    Enters email on the login page and submits it, up to max_tries times in the
    same browser when it's rejected. Once by default: trying again soon after, in
    the same browser and on the same IP, has so far always been rejected too, as if
    reCAPTCHA scores the session rather than the click, so a new browser and IP is
    the better bet.
    """
    sb.click(REVEAL_EMAIL)
    sleep(pause)
    sb.send_keys(EMAIL_INPUT, email)
    for attempt in range(1, max_tries + 1):
        sleep(pause)
        if submit_email(sb):
            return
        if attempt < max_tries:
            logger.info(f"Trying email again ({attempt}/{max_tries} rejected)")
            sleep(retry_delay)
    raise LoginRejectedError(f"Email lookup rejected {max_tries} times")


def login(sb, email: str, ms_client_id: str, ms_authority: str, ms_secret: str,
          ms_mailbox: Optional[str] = None, email_timeout: int = 120,
          timeout: int = 30, max_email_tries: int = 1) -> None:
    """
    Logs in with the code Trustpilot emails to email, read from the Outlook mailbox
    ms_mailbox -- email's own if None. They differ when email is delivered to
    another mailbox, e.g. a plus address, info+tesco@orthogonalresearch.com, to
    info@orthogonalresearch.com. Signs email up, under a random name, if it has no
    account yet.

    Examples
    --------
    >>> login(sb, "info+tesco@orthogonalresearch.com", ms_client_id, ms_authority,
    ...       ms_secret, ms_mailbox="info@orthogonalresearch.com")
    """
    # emails from before this are another login's
    after = datetime.now(timezone.utc)
    sb.open(f"{BASE_URL}{LOGIN_PATH}?redirect=%2f")
    time.sleep(20)
    accept_cookies(sb)
    time.sleep(10)
    enter_email(sb, email, max_tries=max_email_tries)
    if sb.cdp.is_element_present(NAME_INPUT):
        logger.info(f"Signing up {email}")
        sb.send_keys(NAME_INPUT, "".join(random.choices(string.ascii_lowercase, k=8)))
        sb.click(SIGNUP_SUBMIT)
    code = get_login_code(ms_mailbox or email, ms_client_id, ms_authority, ms_secret,
                          timeout=email_timeout, after=after, to=email)
    sb.send_keys(CODE_INPUT, code)
    # the login page redirects once the code's accepted
    start_time = time.time()
    while LOGIN_PATH in sb.cdp.get_current_url():
        if time.time() - start_time > timeout:
            raise TimeoutError("Timed out waiting for login")
        time.sleep(1)
    logger.info("Logged in")


def get_fetch_xhr_responses_matching(logs: List[Dict], url_pattern: str) -> List[Dict]:
    """Gets Fetch/ XHR responses from logs whose URL matches the regex url_pattern."""
    return [log for log in logs
            if log["method"] == "Network.responseReceived"
            and log["params"]["type"] in ("XHR", "Fetch")
            and re.search(url_pattern, log["params"]["response"]["url"])]
