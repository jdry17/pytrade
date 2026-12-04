import logging
import os
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Collection, Union, List, Dict, Tuple
from urllib import parse

import pandas as pd
from bs4 import BeautifulSoup
from pytrade.net.http import HttpRequest, HttpMethod, _send_request
from pytrade.utils.collections import ensure_list
from pytrade.utils.files import delete_file_if_exists, wait_for_file
from pytrade.utils.retry import retry
from pytrade.utils.time import get_equally_spaced_times, sleep, ISO_8601_FORMAT
from seleniumbase import BaseCase
from tqdm import tqdm

logger = logging.getLogger(__name__)

REPORTS = {
    "raw_review_data": "review_export_report.csv",
    "avg_stars_by_date": "avg_stars_by_date_report.csv",
    "review_volume_by_date": "review_volume_by_date_report.csv",
    "cumulative_ratings": "rating_by_country_report.csv",
}

EXPORT_ROWS = {
    "raw_review_data": "Raw Review Data",
    "avg_stars_by_date": "Avg Stars by Date",
    "review_volume_by_date": "Review Volume by Date",
    "cumulative_ratings": "Cumulative Ratings",
}

COLUMN_DTYPES = {
    "avg_stars_by_date": {
        "Avg Stars": "float",
        "Count": "Int64",
    },
    "review_volume_by_date": {
        "Count": "Int64",
    },
    # data is sometimes nan, so must convert to Int64 rather than int
    "cumulative_ratings": {
        "1Star": "Int64",
        "2Star": "Int64",
        "3Star": "Int64",
        "4Star": "Int64",
        "5Star": "Int64",
        "Total": "Int64",
        "Average": float
    }
}


def login(sb, email, password):
    sb.open("https://app.appbot.co/users/sign_in")
    sb.wait_for_element("input[type='email']")
    sb.send_keys("input[type='email']", email)
    sb.send_keys("input[type='password']", password)
    sb.click("input[type='submit']")


def get_apps(sb: BaseCase) -> List:
    """
    Must be on page: https://app.appbot.co/myapps
    """
    try:
        sb.wait_for_element_present("div.ma2-app-list div.t-table__row", timeout=10)
        soup = BeautifulSoup(sb.get_page_source(), features="lxml")
        out = []
        for row in soup.select("div.t-table__row[data-app-id]"):
            app_id = int(row["data-app-id"])

            # App name
            name_tag = row.select_one(".ma2-name a.b-link--header")
            name = name_tag.get_text(strip=True) if name_tag else None

            # Store (ios / google)
            store = None
            if row.select_one(".b-platform--ios"):
                store = "iOS"
            elif row.select_one(".b-platform--google_play"):
                store = "Google Play"

            if name and store:
                out.append({
                    "id": app_id,
                    "name": name,
                    "store": store,
                })
        return out
    except:
        return []


def get_mappings(apps: List) -> pd.Series:
    mappings = pd.DataFrame(apps)
    mappings = mappings.rename(
        columns={"id": "App ID", "name": "App Name", "store": "App Store"})
    return mappings.set_index(["App Name", "App Store"])["App ID"]


def remove_apps_from_ui(sb: BaseCase):
    sb.open("https://app.appbot.co/myapps")
    if get_apps(sb):
        sb.click('input[data-select-all-checkbox="true"]', timeout=10)
        sb.wait_for_element('button.ma2-multi-destroy', timeout=10)
        # TODO: need to fix.. page hangs here
        sb.click('button.ma2-multi-destroy')
        sb.wait_for_and_accept_alert(timeout=5)
    # TODO: wait until welcome! message


def get_app_id(name: str, country_code: str, store, cookies, user_agent: str):
    if store not in ["ios", "google"]:
        raise ValueError('Store must be "ios" or "google"')

    req = HttpRequest(
        base_url="https://app.appbot.co",
        endpoint=f"/data/sources/search/{store}",
        headers={
            "User-Agent": user_agent,
            "origin": "https://app.appbot.co",
            "referer": "https://app.appbot.co/sources/search",
        },
        cookies=cookies,
        json={"search": {"text": name, "country_code": country_code}},
        method=HttpMethod.POST,
    )
    res = retry(_send_request, args=(req,)).json()

    out = []
    for app in res["search"]:
        if app["name"] == name:
            out.append(app["id"])
    if len(out) == 0:
        raise ValueError("No app ID found")
    if len(out) == 1:
        return out[0]
    raise ValueError("Multiple app IDs found")


def get_cookies(sb):
    sb.open("https://app.appbot.co/sources/search")
    cookies = sb.execute_cdp_cmd("Network.getAllCookies", {})
    return {x["name"]: x["value"] for x in cookies["cookies"] if
            "appbot.co" in x["domain"]}


def add_apps(ids: List[int], cookies, user_agent: str):
    """
    Get user agent with:
    user_agent = sb.execute_script("return navigator.userAgent;")
    """
    logger.info(f"Adding apps: {ids}")
    req = HttpRequest(
        base_url="https://app.appbot.co",
        endpoint="/data/myapps",
        headers={
            "User-Agent": user_agent,
            "origin": "https://app.appbot.co",
            "referer": "https://app.appbot.co/sources/search",
        },
        cookies=cookies,
        json={"id": ids},
        method=HttpMethod.POST
    )
    res = _send_request(req, raise_for_status=True)
    return res


def remove_apps(ids: List[int], cookies, user_agent: str):
    """
    Get user agent with:
    user_agent = sb.execute_script("return navigator.userAgent;")
    """
    logger.info(f"Removing apps: {ids}")
    # noinspection PyTypeChecker
    req = HttpRequest(
        base_url="https://app.appbot.co",
        endpoint="/data/myapps",
        headers={
            "User-Agent": user_agent,
            "origin": "https://app.appbot.co",
            "referer": "https://app.appbot.co/sources/search",
        },
        cookies=cookies,
        # can use data below.. but easier to pass json
        json={"id": ids},
        method=HttpMethod.DELETE
    )
    res = _send_request(req, raise_for_status=True)
    return res


def select_all_apps(sb: BaseCase):
    sb.click("div.application__filter__select-apps-multi")
    selector = 'div[data-testid="multi-select-option"] input[type="checkbox"]'
    if not sb.is_checked(selector):
        print("checking")
        sb.click(selector)
    else:
        print("already checked")
    # must click header to commit selection
    sb.click("div.application__filter__header")


def _map_app_names(data: pd.DataFrame, app_ids: pd.Series) -> pd.DataFrame:
    data = pd.merge(data, app_ids.reset_index(), on=["App Name", "App Store"],
                    how="left")
    unmapped = list(data.loc[data["App ID"].isnull()][["App Name", "App Store"]
                    ].drop_duplicates().itertuples(index=False, name=None))
    if unmapped:
        logger.warning(f"Unknown app ID for: {unmapped}")

    data = data.loc[~data["App ID"].isnull()]
    data["App ID"] = data["App ID"].astype(int)
    return data.drop(columns=["App Name", "App Store"])


def process_avg_stars_by_date(data: pd.DataFrame, app_ids: pd.Series):
    dtypes = COLUMN_DTYPES["avg_stars_by_date"]
    data["Date"] = pd.to_datetime(data["Date"])
    data = _map_app_names(data, app_ids).set_index(["Date", "App ID"]).sort_index()
    return data[dtypes.keys()].astype(dtypes)


def process_review_volume_by_date(data: pd.DataFrame, app_ids: pd.Series):
    dtypes = COLUMN_DTYPES["review_volume_by_date"]
    data["Date"] = pd.to_datetime(data["Date"])
    data = _map_app_names(data, app_ids).set_index(["Date", "App ID"]).sort_index()
    return data[dtypes.keys()].astype(dtypes)


def process_cumulative_ratings(data: pd.DataFrame, app_ids: pd.Series):
    dtypes = COLUMN_DTYPES["cumulative_ratings"]
    data["Time"] = pd.to_datetime(data["Time"]).dt.tz_localize(None)
    data = _map_app_names(data, app_ids).set_index(
        ["Time", "App ID", "Country"]).sort_index()
    data = data[dtypes.keys()].astype(dtypes)
    return data


def enter_on_element(sb, selector):
    # this is only way I could get enter to trigger start/ end date change
    sb.execute_script(f"""
    document.querySelector('{selector}').dispatchEvent(new KeyboardEvent('keydown', {{key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true}}));
    """)


def set_times(sb: BaseCase, start_time, end_time):
    start_time_str = start_time.strftime("%Y-%m-%d")
    end_time_str = end_time.strftime("%Y-%m-%d")

    # for some reason it only works if you update, clear then update again!
    sb.update_text('input[name="startDate"]', start_time_str)
    sb.clear('input[name="startDate"]')
    sb.update_text('input[name="startDate"]', start_time_str)
    sleep(3)
    enter_on_element(sb, 'input[name="startDate"]')

    sb.update_text('input[name="endDate"]', end_time_str)
    sb.clear('input[name="endDate"]')
    sb.update_text('input[name="endDate"]', end_time_str)
    sleep(3)
    enter_on_element(sb, 'input[name="endDate"]')
    sb.click("div.application__filter__header")
    sleep(2)
    # must refresh page to ensure selected dates are applied
    sb.refresh()


def _export_data(sb: BaseCase, app_ids: Collection[int], mappings: pd.Series,
                 metric: str, start_date: datetime,
                 end_date: datetime, download_dir: str = "downloaded_files",
                 file_wait: timedelta = timedelta(seconds=60)) -> pd.DataFrame:
    """
    Exports data between start and end dates (inclusive).
    """
    if len(app_ids) > 25:
        raise ValueError("Only 25 apps may be selected at once")

    if metric not in ["avg_stars_by_date", "review_volume_by_date",
                      "cumulative_ratings"]:
        raise ValueError("Error exporting data; invalid metric")

    params = parse.parse_qs(parse.urlparse(sb.get_current_url()).query)

    apps_ = None
    if "apps" in params:
        apps_ = set(int(x) for x in params["app"][0].split(" "))
    start_time_str = start_date.strftime("%Y-%m-%d")
    end_time_str = end_date.strftime("%Y-%m-%d")

    if not ((params["start"][0] == start_time_str) and
            (params["end"][0] == end_time_str) and (
                    apps_ is not None and apps_ == app_ids)):
        # better to set start/ end in url since date picker is buggy
        sb.open(f"https://app.appbot.co/exports?start={start_time_str}"
                f"&end={end_time_str}&app={'+'.join([str(x) for x in app_ids])}")

    sleep(5)
    set_times(sb, start_date, end_date)

    select_all_apps(sb)
    sleep(1)
    path = os.path.join(download_dir, REPORTS[metric])
    delete_file_if_exists(path)

    sb.click(f'div[data-appbot-export-row="{EXPORT_ROWS[metric]}"] button')
    sb.click('a[data-appbot-action-button="csv"]')

    wait_for_file(path, timeout=file_wait)

    data = pd.read_csv(path)
    if metric == "avg_stars_by_date":
        data = process_avg_stars_by_date(data, mappings)
    elif metric == "review_volume_by_date":
        data = process_review_volume_by_date(data, mappings)
    else:
        data = process_cumulative_ratings(data, mappings)
    os.remove(path)
    times = data.index.get_level_values(0)
    # raise error if data outside of start/ end times since sometimes date selection
    # doesn't seem to work
    if times.max().date() > end_date.date():
        raise ValueError("Error exporting data; data exists beyond end date")
    if times.min().date() < start_date.date():
        raise ValueError("Error exporting data; data exists before start date")
    return data


def export_data(sb: BaseCase, app_ids: Collection[int], chunk_size: timedelta,
                metric: Union[str, Collection[str]], mappings: pd.Series,
                start_time: datetime, end_time: datetime,
                download_dir: str = "downloaded_files",
                file_wait: timedelta = timedelta(seconds=60),
                delay: Union[int, Tuple[int, int]] = 10) -> Dict:
    """
    Exports data between start (inclusive) and end times (inclusive) for specified
    app IDs and metrics.
    """
    sb.open(f"https://app.appbot.co/exports?&app={'+'.join(str(x) for x in app_ids)}")
    start_time_str = start_time.strftime(ISO_8601_FORMAT)
    end_time_str = end_time.strftime(ISO_8601_FORMAT)
    logger.info(f"Exporting data; {app_ids=}, start_time={start_time_str},"
                f" end_time={end_time_str}, {metric=}")

    metrics = ensure_list(metric)
    if any(x not in ["avg_stars_by_date", "review_volume_by_date", "cumulative_ratings"]
           for x in metrics):
        raise ValueError("Error exporting data; invalid metric")

    times = get_equally_spaced_times(start_time, end_time, chunk_size)
    if end_time not in times:
        times.append(end_time)

    data = defaultdict(list)
    for i in tqdm(range(1, len(times))):
        for metric in metrics:
            data_ = _export_data(
                sb=sb, app_ids=app_ids, mappings=mappings, metric=metric,
                start_date=times[i - 1], end_date=times[i],
                download_dir=download_dir, file_wait=file_wait)
            # must subtract timedelta below to ensure no duplicate rows
            data[metric].append(
                data_.loc[times[i - 1]:times[i] - timedelta(milliseconds=1)])
        sleep(delay)

    res = {}
    for metric in metrics:
        # _sort_index is called in _export_data, so we don't need to sort again here,
        # but we do so just to be safe
        res[metric] = pd.concat(data[metric], axis=0).sort_index()
    return res
