import logging
import os
import re
from datetime import datetime
from datetime import timedelta
from typing import List, Union, Tuple, Optional

import numpy as np
import pandas as pd
from pytrade.net.webdriver import screenshot
from pytrade.utils.time import get_equally_spaced_times, ISO_8601_FORMAT
from pytrade.utils.time import sleep
from selenium.webdriver.common.by import By
from seleniumbase import BaseCase
from tqdm import tqdm

logger = logging.getLogger(__name__)


# TODO: get other stats too
# button[data-testid='pills-entrances-item']
# button[data-testid='pills-visitors-item']
# button[data-testid='pills-pageViewsPerVisit-item']
# button[data-testid='pills-purchasesPerVisit-item']
# button[data-testid='pills-avgVisitDuration-item']
# button[data-testid='pills-bouncesPerVisit-item']

# button[data-testid='pills-direct-item']
# button[data-testid='pills-aiAssistants-item']
# button[data-testid='pills-referral-item']
# button[data-testid='pills-searchOrganic-item']
# button[data-testid='pills-aiSearch-item']
# button[data-testid='pills-searchPaid-item']
# button[data-testid='pills-socialOrganic-item']
# button[data-testid='pills-socialPaid-item']
# button[data-testid='pills-mail-item']
# button[data-testid='pills-displayAd-item']


def login(sb, email, password):
    email_xpath = "//input[@type='email']"
    sb.find_element(By.XPATH, email_xpath).send_keys(email)
    password_xpath = "//input[@type='password']"
    sb.find_element(By.XPATH, password_xpath).send_keys(password)
    login_xpath = "//button[@type='submit']"
    sb.find_element(By.XPATH, login_xpath).click()


def add_competitor(sb, domain):
    add_competitor_xpath = "//button[@data-testid='add-competitor']"
    sb.find_element(By.XPATH, add_competitor_xpath).click()
    add_competitor_input_xpath = "//input[@placeholder='Competitor']"
    sb.find_element(By.XPATH, add_competitor_input_xpath).send_keys(domain)
    confirm_button = "//div[@data-testid='confirm-change']//button"
    sb.find_element(By.XPATH, confirm_button).click()


def remove_competitor(sb, i):
    els = sb.find_elements(By.CSS_SELECTOR, 'svg[data-testid="remove-competitor"]')
    els[i].click()


def get_num_competitors(sb):
    els = sb.find_elements(By.CSS_SELECTOR,
                           'div[data-ui-name="TagContainer"][data-testid="edit-area"]')
    return len(els)


def change_competitor(sb, i, domain):
    els = sb.find_elements(By.CSS_SELECTOR,
                           'div[data-ui-name="TagContainer"][data-testid="edit-area"]')
    els[i].click()
    input_css = 'input[data-testid="target-edit__input"]'
    sb.type(input_css, domain)
    confirm_button = "//div[@data-testid='confirm-change']//button"
    sb.find_element(By.XPATH, confirm_button).click()


def set_competitors(sb, domains):
    domains = list(domains)
    if len(domains) == 1:
        # dom structure is different for a single domain vs multiple; so
        # we ensure at least two domains
        domains = [domains[0], "example.com"]
    zero_domain = sb.find_element(By.XPATH, "//div[@data-ui-name='TagContainer']").text
    n = get_num_competitors(sb)
    diff = len(domains) - n
    if diff > 0:
        for i in range(diff):
            add_competitor(sb, f"x{i}.com")
    elif diff < 0:
        for i in range(abs(diff)):
            # setting competitor to existing domain removes it
            change_competitor(sb, 1, zero_domain)
    for i in range(len(domains)):
        change_competitor(sb, i, domains[i])


def export_data(sb: BaseCase, panel="traffic-trend", timeout: int = 20):
    export_xpath = f"//div[data-testid='{panel}']//button[data-testid='export-trigger']"
    sb.wait_for_element(By.XPATH, export_xpath, timeout=timeout)
    sb.find_element(By.XPATH, export_xpath).click()
    csv_xpath = "//span[data-testid='export-csv']"
    sb.find_element(By.XPATH, csv_xpath).click()


def get_select_start_year(sb):
    css = "div[data-testid='historical-filter-header']"
    els = sb.find_elements(By.CSS_SELECTOR, css)
    els = [int(e.text) for e in els]
    if els[1] > els[0]:
        return els[0]
    return els[1]


def set_history(sb: BaseCase, start_time, end_time, timeout: int = 20):
    # we conservatively force period to be less than 300 days
    # to ensure daily data can always be obtained
    if start_time - end_time > timedelta(days=300):
        raise ValueError("Period mustn't exceed 300 days")

    history_select_trigger = "button[data-testid='history-selector-trigger']"
    sb.wait_for_element(history_select_trigger, timeout=timeout)
    sb.click(history_select_trigger)

    # simpler to just get data for past year if start time within
    # past year as sometimes
    if datetime.utcnow() - start_time < timedelta(days=365):
        logger.info("Clicking last 1 year")
        sb.click("//button//div[contains(text(), 'Last 1 year')]", By.XPATH)
        return

    start_year = start_time.year

    start_year_ = get_select_start_year(sb)
    if start_year_ < start_year:
        # add 3 as some clicks don't seem to register
        for i in range((start_year - start_year_) + 3):
            logger.info("Clicking next")
            sb.click("button[data-testid='historical-filter-next']")
            sleep(1)
            if get_select_start_year(sb) == start_year:
                break
        else:
            raise Exception("Error setting start year")
    if start_year_ > start_year:
        # add 3 as some clicks don't seem to register
        for i in range((start_year_ - start_year) + 3):
            logger.info("Clicking prev")
            sb.click("button[data-testid='historical-filter-prev']")
            sleep(1)
            if get_select_start_year(sb) == start_year:
                break
        else:
            raise Exception("Error setting start year")

    sb.click(f"div[aria-label='{start_time.strftime('%B %Y')}']")
    sb.click(f"div[aria-label='{end_time.strftime('%B %Y')}']")
    sb.click("button[data-ui-name='MonthRangePicker.Apply']")


def set_frequency(sb, freq="day", timeout: int = 20):
    """
    freq can be day, week or month.
    """
    logger.info(f"Setting frequency: {freq}")
    selector = "button[data-testid='granularity-trigger']"
    sb.wait_for_element(selector, timeout=timeout)
    sb.click(selector)
    sb.click(f"div[data-testid='granularity-option-{freq}']")


def set_device(sb, device="all_devices", timeout: int = 20):
    """
    device can be all_devices, mobile or desktop
    """
    logger.info(f"Setting device: {device}")
    selector = "button[data-testid='device-trigger']"
    sb.wait_for_element(selector, timeout=timeout)
    sb.click(selector)
    sb.click(f"div[data-testid='device-option-{device}']")


def _parse_week_end_time(date_str, current_year, prev_month):
    """Parse the end date from a weekly range string like 'Dec 26, 2016 – Jan 1, 2017' or 'Jan 2 – 8'."""
    parts = date_str.split(" – ")
    start_part = parts[0].strip()
    end_part = parts[1].strip()

    # Parse start month for context when end only has day
    start_match = re.match(r'([A-Za-z]{3})\s+\d+', start_part)
    start_month = datetime.strptime(start_match.group(1), '%b').month if start_match else None

    # Parse end: could be "Jan 1, 2017", "Feb 5", or just "8"
    end_match = re.match(r'(?:([A-Za-z]{3})\s+)?(\d+)(?:,\s+(\d{4}))?', end_part)
    end_month_str, end_day_str, end_year_str = end_match.groups()

    end_day = int(end_day_str)

    if end_month_str:
        end_month = datetime.strptime(end_month_str, '%b').month
    else:
        end_month = start_month

    if end_year_str:
        end_year = int(end_year_str)
    else:
        end_year = current_year + 1 if end_month < prev_month else current_year

    return datetime(end_year, end_month, end_day), end_year, end_month


def read_file(download_dir: str, freq: str = "day"):
    pattern = re.compile(
        r"Traffic\ Trend_.*_(?:(?P<start_month>[A-Za-z]{3})(?:\s+(?P<start_year>\d{4}))?\s+–\s+(?P<end_month>[A-Za-z]{3})\s+(?P<end_year>\d{4})|(?P<single_month>[A-Za-z]{3})\s+(?P<single_year>\d{4}))",
        re.VERBOSE,
    )

    filename = next((f for f in os.listdir(download_dir) if pattern.search(f)), None)
    if filename is None:
        raise FileNotFoundError("CSV not found")

    match = pattern.search(filename)

    if match.group("single_month"):
        start_month = end_month = match.group("single_month")
        start_year = end_year = match.group("single_year")
    else:
        start_month = match.group("start_month")
        end_month = match.group("end_month")
        end_year = match.group("end_year")
        start_year = match.group("start_year") or end_year

    start_period = pd.to_datetime(f"{start_month} {start_year}", format="%b %Y")
    end_period = pd.to_datetime(f"{end_month} {end_year}", format="%b %Y")

    file_path = os.path.join(download_dir, filename)
    logger.info(f"Reading file: {file_path}")

    data = pd.read_csv(file_path, thousands=",")

    logger.info(f"CSV head:\n{data.head()}")
    logger.info(f"CSV tail:\n{data.tail()}")

    if freq == "week":
        dates = []
        current_year = start_period.year
        prev_month = start_period.month
        for date_str in data["Date"]:
            dt, current_year, prev_month = _parse_week_end_time(
                date_str, current_year, prev_month)
            dates.append(dt)
        data["Date"] = pd.to_datetime(dates)
    else:
        # Parse month/day using leap year base
        md = pd.to_datetime(
            "2000 " + data["Date"],
            format="%Y %b %d"
        )

        months = pd.period_range(start=start_period, end=end_period, freq="M")

        years = []
        current_month_idx = 0

        for date in md:
            if date.month != months[current_month_idx].month:
                current_month_idx += 1
            years.append(months[current_month_idx].year)

        data["Date"] = pd.to_datetime(
            {
                "year": years,
                "month": md.dt.month,
                "day": md.dt.day,
            }
        )

    data = data.set_index("Date")
    return data


def remove_files(download_dir: str):
    paths = os.listdir(download_dir)
    pattern = re.compile(r"Traffic Trend")
    for p in paths:
        if pattern.search(p):
            abs_path = os.path.join(download_dir, p)
            logger.info(f"Removing file: {abs_path}")
            os.remove(abs_path)


def get_traffic(sb: BaseCase, domains: List[str], start_time: datetime, end_time: datetime,
                delay: Union[Tuple[int, int], int], freq: str = "day", device: Optional[str] = None, *,
                download_dir: str = "downloaded_files",
                screenshot_dir: Optional[str] = None) -> pd.DataFrame:
    """
    If no traffic for a day, Semrush return a 0 in the CSV.
    """
    logger.info(f"Getting traffic; domains={','.join(domains)},"
                f" start_time={start_time.strftime(ISO_8601_FORMAT)},"
                f" end_time={end_time.strftime(ISO_8601_FORMAT)}")
    remove_files(download_dir)
    set_competitors(sb, domains)
    times = get_equally_spaced_times(start_time, end_time, period=pd.Timedelta("330D"))
    if end_time not in times:
        times.append(end_time)
    logger.info(f"Times: {times}")

    data = []
    for i in tqdm(range(len(times) - 1)):
        if i > 0:
            sleep(delay)
        chunk_start_time = times[i]
        chunk_end_time = times[i + 1]
        set_history(sb, chunk_start_time, chunk_end_time)
        if i == 0:
            sleep(5)
            set_frequency(sb, freq)
            if device is not None:
                set_device(sb, device)
        sleep(2)
        # could alternatively look for history-chart-skeleton to not be visible since
        # that is shown as placeholder
        try:
            sb.wait_for_element_visible(
                'div[data-testid="traffic-trend"] svg[data-testid="history-chart-plot"]',
                timeout=20)
        except Exception:
            # no chart is rendered at all when there's no data for the domains
            sb.wait_for_element_visible(
                'div[data-testid="traffic-trend"] div[data-ui-name="WidgetNoData"]', timeout=20)
            logger.info(f"No data for period:"
                        f" {chunk_start_time.strftime(ISO_8601_FORMAT)} -"
                        f" {chunk_end_time.strftime(ISO_8601_FORMAT)}")
            screenshot(sb, screenshot_dir)
            continue
        screenshot(sb, screenshot_dir)
        export_data(sb)
        sleep(5)
        data_ = read_file(download_dir, freq)
        data.append(data_)
        remove_files(download_dir)
    if not data:
        return pd.DataFrame(columns=domains, dtype=int,
                            index=pd.DatetimeIndex([], name="Date"))
    data = pd.concat(data)
    data = data.loc[~data.index.duplicated(keep="last")].sort_index()
    # data sometimes contains nan/ inf values somehow?
    # must take intersection below since might not have data for all domains
    data = data[data.columns.intersection(domains)]
    return data.replace([np.nan, np.inf, -np.inf], -1).astype(int)
