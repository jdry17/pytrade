import logging
import time

import pandas as pd
from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By

from pytrade.net.webdriver import element_exists

logger = logging.getLogger(__name__)

INVALID_TIMES = [
    "daily average",
    "weekly average",
    "last 14 days",
    "last 30 days",
    "last 60 days",
    "last 180 days",
    "last 365 days",
    "last 3 years",
    "last 10 years"
]

# shown in place of the stats rows for usernames Social Blade has only just
# started tracking
NEW_CREATOR_TEXT = "This creator is new to our database"

# matched on type + text rather than class, as the classes are tailwind
# utilities and churn with any restyle
LOGIN_BUTTON_XPATH = "//button[contains(text(), 'Login')]"

# shown instead of stats for channels below Social Blade's minimum
# subscriber count; the count itself varies so match on a substring
MIN_SUBSCRIBER_TEXT = "doesn't currently meet the minimum subscriber/follower count"


class SocialBladeError(Exception):
    pass


def set_lookback(sb, lookback="Last 30 Days"):
    # bizarrely starts-with doesn't work in wait_for_element; so use contains instead
    sb.wait_for_element("//button[contains(text(), 'Last ')]", by="xpath", timeout=30)
    sb.click("//button[starts-with(text(), 'Last ')]", by="xpath")
    sb.wait_for_element(f"//div//span[text()='{lookback}']", timeout=30)
    sb.click(f"//div//span[text()='{lookback}']", by="xpath")
    time.sleep(10)


def accept_privacy_policy(sb):
    if element_exists(sb, "iframe[id^='sp_message_iframe_']", timeout=30):
        logger.info("Accepting privacy policy")
        sb.switch_to_frame("iframe[id^='sp_message_iframe_']")
        sb.wait_for_element("button[title='Accept All']", timeout=30)
        sb.click("button[title='Accept All']")
        sb.switch_to_default_content()
    else:
        logger.info("Privacy policy modal not found")


def login(sb, email, password):
    # the login button is what tells us we're logged out - with a warm profile
    # (see driver_user_data_dir) /login redirects and never renders the form
    sb.open("https://socialblade.com/login")
    if element_exists(sb, LOGIN_BUTTON_XPATH, by="xpath", timeout=30):
        logger.info("Logging in")
        sb.solve_captcha()
        email_xpath = "//input[@type='email']"
        sb.find_element(By.XPATH, email_xpath).send_keys(email)
        password_xpath = "//input[@type='password']"
        sb.find_element(By.XPATH, password_xpath).send_keys(password)
        time.sleep(2)
        sb.find_element(By.XPATH, LOGIN_BUTTON_XPATH).click()
        time.sleep(2)
    else:
        logger.info("Already logged in")


def str_to_int(x):
    x = x.strip()
    multipliers = {
        "K": 1e3,
        "M": 1e6,
        "B": 1e9,
    }
    suffix = x[-1]
    if suffix in multipliers:
        return int(float(x[:-1]) * multipliers[suffix])
    return int(float(x))


def get_channel_stats(sb, channel_id, lookback="Last 30 Days"):
    """
    Examples
    --------
    cm = SB(uc=True, test=True, locale="en", headed=True, ad_block=True)
    sb = cm.__enter__()
    sb.activate_cdp_mode("https://socialblade.com/login")
    accept_privacy_policy(sb)
    login(sb)
    stats = get_channel_stats(sb, "UCtxD0x6AuNNqdXO9Wp5GHew")
    """
    sb.open(f"https://socialblade.com/youtube/channel/{channel_id}")
    try:
        set_lookback(sb, lookback)
    except Exception:
        # only reasons the lookback button wouldn't show up: it's a 404
        # page, or the channel is below the minimum subscriber count
        soup = BeautifulSoup(sb.get_page_source(), features="lxml")
        if soup.find("h1", string="404"):
            raise SocialBladeError(f"Channel not found: {channel_id}")
        if MIN_SUBSCRIBER_TEXT in soup.get_text():
            raise SocialBladeError(f"Channel has insufficient subscribers: {channel_id}")
        raise
    soup = BeautifulSoup(sb.get_page_source(), features="lxml")
    table = soup.find("table")
    for row in table.find_all("tr"):
        if NEW_CREATOR_TEXT in row.get_text():
            logger.info("No stats yet for %s", channel_id)
            row.decompose()
    data = pd.read_html(str(table))[0]
    # the empty skeleton row in the footer
    data = data.dropna(how="all")
    data = data[["Date", "subscribers.1", "views.1", "videos.1"]]
    data.columns = ["time", "subscribers", "views", "videos"]
    # remove summary rows at bottom
    data = data.loc[~data["time"].str.lower().isin(INVALID_TIMES)]
    data["time"] = pd.to_datetime(data["time"].str[3:])
    str_cols = data.dtypes.loc[data.dtypes == "object"].index
    data[str_cols] = data[str_cols].map(str_to_int)
    return data.set_index("time").sort_index().astype(int)


# TODO: merge with get_channel_stats
def get_instagram_stats(sb, username, lookback="Last 30 Days"):
    """
    """
    sb.open(f"https://socialblade.com/instagram/user/{username}")
    try:
        set_lookback(sb, lookback)
    except Exception:
        # only reason the lookback button wouldn't show up: it's a 404 page
        soup = BeautifulSoup(sb.get_page_source(), features="lxml")
        if soup.find("h1", string="404"):
            raise SocialBladeError(f"Username not found: {username}")
        raise
    soup = BeautifulSoup(sb.get_page_source(), features="lxml")
    table = soup.find("table")
    for row in table.find_all("tr"):
        if NEW_CREATOR_TEXT in row.get_text():
            logger.info("No stats yet for %s", username)
            row.decompose()
    data = pd.read_html(str(table))[0]
    # the empty skeleton row in the footer
    data = data.dropna(how="all")
    data = data[["Date", "followers.1", "following.1", "media count.1"]]
    data.columns = ["time", "followers", "following", "media count"]
    # remove summary rows at bottom
    data = data.loc[~data["time"].str.lower().isin(INVALID_TIMES)]
    data["time"] = pd.to_datetime(data["time"].str[3:])
    str_cols = data.dtypes.loc[data.dtypes == "object"].index
    data[str_cols] = data[str_cols].map(str_to_int)
    return data.set_index("time").sort_index().astype(int)


def get_tiktok_stats(sb, username, lookback="Last 30 Days"):
    """
    Parameters
    ----------
    username : str
        Can be handle or account ID.

    Returns
    -------
    Stats.
    """
    sb.open(f"https://socialblade.com/tiktok/user/{username}")
    try:
        set_lookback(sb, lookback)
    except Exception:
        # only reason the lookback button wouldn't show up: it's a 404 page
        soup = BeautifulSoup(sb.get_page_source(), features="lxml")
        if soup.find("h1", string="404"):
            raise SocialBladeError(f"Username not found: {username}")
        raise
    soup = BeautifulSoup(sb.get_page_source(), features="lxml")
    table = soup.find("table")
    for row in table.find_all("tr"):
        if NEW_CREATOR_TEXT in row.get_text():
            logger.info("No stats yet for %s", username)
            row.decompose()
    data = pd.read_html(str(table))[0]
    # the empty skeleton row in the footer
    data = data.dropna(how="all")
    data = data[["Date", "followers.1", "following.1", "likes.1", "videos.1"]]
    data.columns = ["time", "followers", "following", "likes", "videos"]
    # remove summary rows at bottom
    data = data.loc[~data["time"].str.lower().isin(INVALID_TIMES)]
    data["time"] = pd.to_datetime(data["time"].str[3:])
    str_cols = data.dtypes.loc[data.dtypes == "object"].index
    data[str_cols] = data[str_cols].map(str_to_int)
    return data.set_index("time").sort_index().astype(int)
