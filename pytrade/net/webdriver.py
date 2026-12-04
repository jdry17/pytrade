import base64
import json
import logging
import os
import subprocess
import tempfile
import time
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Optional, Dict, List, Any, Tuple

import mycdp
from selenium import webdriver
from selenium.common import TimeoutException
from selenium.webdriver.chrome.webdriver import WebDriver
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.wait import WebDriverWait
from seleniumbase import BaseCase
from xvfbwrapper import Xvfb

from pytrade.data.fs import write_file
from pytrade.net.constants import USER_AGENT
from pytrade.net.http import parse_url
from pytrade.utils.files import get_file_name
from pytrade.utils.time import get_utc_ts

logger = logging.getLogger(__name__)


@contextmanager
def init_xvfb(vnc_port: Optional[int] = None, display: Optional[int] = None):
    """
    Start a virtual (Xvfb) display, as a context manager - the display (and
    the VNC server, if any) is closed when the `with` block exits.

    Needed on any host without a real X server, e.g. a k8s pod, to run a
    headed browser.

    Parameters
    ----------
    vnc_port
        If set, also serve the virtual display over VNC on this port via
        `x0vncserver`, so it can be watched live - e.g. with
        `kubectl port-forward` to this port from outside the pod. The VNC
        server is stopped when this context manager exits.
    display
        X display number to use (the ``N`` in ``:N``). Left unset, Xvfb picks
        a free one at random.

    Examples
    --------
    >>> with init_xvfb(vnc_port=5900):  # doctest: +SKIP
    ...     with SB(uc=True, headed=True,
    ...             chromium_arg="--ozone-platform=x11") as sb:
    ...         sb.activate_cdp_mode("https://example.com/login")
    """
    xvfb_kwargs = {} if display is None else {"display": display}
    with Xvfb(1920, 1080, **xvfb_kwargs) as xvfb:
        vnc_proc = None
        if vnc_port is not None:
            try:
                logger.info(f"Starting VNC server on port: {vnc_port}")
                vnc_proc = subprocess.Popen([
                    "x0vncserver", "-display", f":{xvfb.new_display}",
                    "-rfbport", str(vnc_port), "-SecurityTypes", "None",
                ])
            except OSError:
                logger.exception("Error starting VNC server")
        try:
            yield xvfb
        finally:
            if vnc_proc is not None:
                vnc_proc.terminate()
                vnc_proc.wait()


MANIFEST_JSON = """
{
    "version": "1.0.0",
    "manifest_version": 2,
    "name": "Chrome Proxy",
    "permissions": [
        "proxy",
        "tabs",
        "unlimitedStorage",
        "storage",
        "<all_urls>",
        "webRequest",
        "webRequestBlocking"
    ],
    "background": {
        "scripts": ["background.js"]
    },
    "minimum_chrome_version":"22.0.0"
}
"""

BACKGROUND_JS = """
var config = {
        mode: "fixed_servers",
        rules: {
        singleProxy: {
            scheme: "http",
            host: "%s",
            port: parseInt(%s)
        },
        bypassList: ["localhost"]
        }
    };

chrome.proxy.settings.set({value: config, scope: "regular"}, function() {});

function callbackFn(details) {
    return {
        authCredentials: {
            username: "%s",
            password: "%s"
        }
    };
}

chrome.webRequest.onAuthRequired.addListener(
            callbackFn,
            {urls: ["<all_urls>"]},
            ['blocking']
);
"""


@dataclass
class Proxy:
    host: str
    port: int
    username: Optional[str] = None
    password: Optional[str] = None


def _create_proxy_extension_file(file, proxy: Proxy) -> None:
    background_js = BACKGROUND_JS % (proxy.host, proxy.port, proxy.username,
                                     proxy.password)
    with zipfile.ZipFile(file, "w") as zp:
        zp.writestr("manifest.json", MANIFEST_JSON)
        zp.writestr("background.js", background_js)


def chromedriver(headless: bool = True,
                 executable_path: Optional[str] = None,
                 binary_location: Optional[str] = None,
                 proxy: Optional[Proxy] = None,
                 user_data_dir: Optional[str] = None,
                 data_path: Optional[str] = None,
                 disk_cache_dir: Optional[str] = None,
                 profile_dir: Optional[str] = None,
                 single_process: bool = False,
                 no_zygote: bool = False,
                 exclude_switches: Tuple[str] = (),
                 disable_extensions: bool = False,
                 disable_dev_tools: bool = False,
                 user_agent_override: bool = False,
                 navigator_undefined: bool = False,
                 logging_prefs: Optional[Dict] = None) -> WebDriver:
    """
    Creates a Chrome webdriver.

    Parameters
    ----------
    headless
        Boolean indicating whether driver should be headless.
    executable_path
        Path to chromedriver executable.
    binary_location
        Path to chrome binary.
    proxy
        Optional proxy to use.
    user_data_dir
        Where to store user data. Can be used to reuse cookies, etc., from
        session to session. See https://stackoverflow.com/a/48665557/16136775
        for more details.
    data_path
        Data path.
    disk_cache_dir
        Disk cache dir.
    profile_dir
        Profile directory. Should be something like "Default", or "MyProfile".
    single_process
        Whether to run Chrome using a single process.
    no_zygote
        Whether to run chromedriver with --no-zygote flag.
    exclude_switches
        Switches to exclude.
    logging_prefs
        Logging preferences.

    Returns
    -------
    A WebDriver instance.

    Notes
    -----
    If using this function to create a Chromedriver which will run on AWS lambda,
    where you can only write to the /tmp/ directory, you must set user_data_dir,
    data_path and disk_cache_dir to a directory within /tmp. This is easily done
    using tempfile.mkdtemp. Moreover, you should set single_process and no_zygote
    to True.

    The user data, data, disk cache, profile and download directories must exist
    prior to calling this function - otherwise the webdriver will crash.

    Most of the arguments below have come from:
     https://stackoverflow.com/a/53040904/23987403exclude_switches.
    """
    options = webdriver.ChromeOptions()
    if binary_location is not None:
        options.binary_location = binary_location

    # see: https://stackoverflow.com/questions/50642308/webdriverexception
    # -unknown-error-devtoolsactiveport-file-doesnt-exist-while-t
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-dev-shm-usage")

    if disable_dev_tools:
        options.add_argument("--disable-dev-tools")

    if disable_extensions:
        options.add_argument("--disable-extensions")

    options.add_argument('--disable-blink-features=AutomationControlled')

    options.add_argument('--ignore-ssl-errors=yes')
    options.add_argument('--ignore-certificate-errors')

    # need to specify exclude switches?
    if exclude_switches:
        options.add_experimental_option("excludeSwitches", exclude_switches)

    options.add_experimental_option('useAutomationExtension', False)
    options.add_argument(f"--user-agent={USER_AGENT}")

    options.add_argument("--window-size=1920x1080")
    # set debugging port to avoid "DevToolsActivePort file doesn't exist"
    # error (see: https://stackoverflow.com/a/56638103)
    options.add_argument("--remote-debugging-port=9222")

    if single_process:
        options.add_argument("--single-process")

    if no_zygote:
        # some suggest passing --no-zygote flag is needed to run selenium on
        # AWS lambda (see: https://groups.google.com/a/chromium.org/g/headless-dev/
        # c/qqbZVZ2IwEw/m/01g5QIkRCAAJ)
        options.add_argument("--no-zygote")

    if headless:
        # use "new" headless mode by passing "--headless=new" for better performance
        # versus just passing "--headless"
        options.add_argument("--headless=new")

    if logging_prefs is not None:
        # set logging prefs using set_capability as of selenium 4.10
        # (see: https://stackoverflow.com/a/76795435/23987403)
        options.set_capability("goog:loggingPrefs", logging_prefs)

    if user_data_dir is not None:
        options.add_argument(f"--user-data-dir={user_data_dir}")

    if data_path is not None:
        options.add_argument(f"--data-path={data_path}")

    if disk_cache_dir is not None:
        options.add_argument(f"--disk-cache-dir={disk_cache_dir}")

    if profile_dir is not None:
        options.add_argument(f"--profile-directory={profile_dir}")

    if proxy is not None:
        with tempfile.NamedTemporaryFile(delete=False, dir="/tmp") as f:
            _create_proxy_extension_file(f, proxy)
            options.add_extension(f.name)

    service = webdriver.ChromeService(executable_path)
    driver = webdriver.Chrome(options=options, service=service)

    if user_agent_override:
        driver.execute_cdp_cmd('Network.setUserAgentOverride', {
            "userAgent": USER_AGENT})

    if navigator_undefined:
        driver.execute_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

    return driver


def get_performance_logs(driver) -> List[Dict]:
    """
    Gets all logs since last time driver.get_log was called.
    """
    logs = driver.get_log("performance")
    return [json.loads(x["message"])["message"] for x in logs]


def get_fetch_xhr_requests(logs: List[Dict], *, base_url: Optional[str] = None,
                           endpoint: Optional[str] = None):
    """
    Gets Fetch/ XHR requests from performance logs.
    """
    res = []
    for log in logs:
        params = log["params"]
        # add Document in type in case making direct request to API endpoint
        if (log["method"] == "Network.requestWillBeSent" and
                params["type"] in ("XHR", "Fetch", "Document")):
            url = params["request"]["url"]
            parsed_url = parse_url(url)
            if base_url is not None:
                if parsed_url.base_url != base_url:
                    continue
            if endpoint is not None:
                if parsed_url.endpoint != endpoint:
                    continue
            res.append(log)
    return res


def get_fetch_xhr_responses(logs: List[Dict], *, base_url: Optional[str] = None,
                            endpoint: Optional[str] = None):
    """
    Gets Fetch/ XHR responses from performance logs.
    """
    res = []
    for log in logs:
        params = log["params"]
        # add Document in type in case making direct request to API endpoint
        if (log["method"] == "Network.responseReceived" and
                params["type"] in ("XHR", "Fetch", "Document")):
            url = params["response"]["url"]
            parsed_url = parse_url(url)
            if base_url is not None:
                if parsed_url.base_url != base_url:
                    continue
            if endpoint is not None:
                if parsed_url.endpoint != endpoint:
                    continue
            res.append(log)
    return res


# deprecated, use get_fetch_xhr_requests instead
def get_xhr_requests(logs: List[Dict], *, base_url: Optional[str] = None,
                     endpoint: Optional[str] = None):
    return get_fetch_xhr_requests(logs, base_url=base_url, endpoint=endpoint)


@contextmanager
def listen_network_events(sb):
    """
    Yields a list that fills with CDP mode's network events, in the same form as
    get_performance_logs' -- which needs a WebDriver connection, gone in CDP mode.

    Events are only taken off the websocket while sb.cdp's event loop runs, i.e.
    during an sb.cdp call, so a response arriving after one returns is missed until
    the next.

    Examples
    --------
    >>> with listen_network_events(sb) as events:
    ...     sb.cdp.open(url)
    ...     resps = get_fetch_xhr_responses(pop_network_events(events), base_url=base_url)
    ...     body = get_cdp_response_body(sb, resps[0]["params"]["requestId"])
    """
    events = []

    # not the events' to_json(): mycdp 1.4.0's Request.to_json reads a field it
    # doesn't have
    def on_request(evt):
        events.append({"method": "Network.requestWillBeSent",
                       "params": {"requestId": str(evt.request_id),
                                  "type": evt.type_.value if evt.type_ else None,
                                  "request": {"url": evt.request.url,
                                              "method": evt.request.method,
                                              "headers": dict(evt.request.headers)}}})

    def on_response(evt):
        events.append({"method": "Network.responseReceived",
                       "params": {"requestId": str(evt.request_id),
                                  "type": evt.type_.value,
                                  "response": {"url": evt.response.url,
                                               "status": evt.response.status,
                                               "mimeType": evt.response.mime_type,
                                               "headers": dict(evt.response.headers)}}})

    handlers = {mycdp.network.RequestWillBeSent: on_request,
                mycdp.network.ResponseReceived: on_response}
    page = sb.cdp.page
    for event, handler in handlers.items():
        page.add_handler(event, handler)
    try:
        yield events
    finally:
        # seleniumbase has no way to remove a handler
        for event, handler in handlers.items():
            page.handlers[event].remove(handler)


def pop_network_events(events: List[Dict]) -> List[Dict]:
    """Returns the events listen_network_events has buffered, and clears it."""
    res = list(events)
    events.clear()
    return res


def get_cdp_response_body(sb, request_id: str) -> str:
    """Gets a response's body by its request ID in CDP mode."""
    body, is_base64 = sb.cdp.loop.run_until_complete(sb.cdp.page.send(
        mycdp.network.get_response_body(mycdp.network.RequestId(request_id))))
    return base64.b64decode(body).decode() if is_base64 else body


# DEPRECATED: use element_exists instead
def _element_exists(driver: WebDriver, locator: Any, timeout=10) -> bool:
    try:
        WebDriverWait(driver, timeout).until(EC.presence_of_element_located(locator))
        return True
    except TimeoutException:
        return False


def element_exists(sb, selector, *, by="css selector", timeout=10) -> bool:
    try:
        sb.wait_for_element(selector, by=by, timeout=timeout)
        return True
    except Exception:
        return False



def perimeterx_click_and_hold(driver) -> None:
    captcha_xpath = "//div[contains(@class, 'px-captcha-header')]"
    if _element_exists(driver, (By.XPATH, captcha_xpath), timeout=5):
        logger.info("Attempting to solve PerimeterX challenge")
        action = ActionChains(driver)
        action.send_keys(Keys.TAB)
        action.pause(1)
        action.key_down(Keys.ENTER)
        action.pause(10)
        action.key_up(Keys.ENTER)
        action.perform()
        time.sleep(20)


def write_screenshot(sb: BaseCase, path: str, profile: Optional[str] = None) -> None:
    if not path.startswith("s3://"):
        sb.save_screenshot(path)
    else:
        file_name = get_file_name(path)
        sb.save_screenshot(file_name)
        write_file(file_name, path, profile=profile)
        os.remove(file_name)


def screenshot(sb: BaseCase, screenshot_dir: Optional[str] = None,
               file_name: Optional[str] = None, profile: Optional[str] = None) -> None:
    if screenshot_dir is not None:
        if file_name is None:
            file_name = f"{int(get_utc_ts() * 1000)}.png"
        path = f"{screenshot_dir}/{file_name}"
        logger.info(f"Writing screenshot: {path}")
        write_screenshot(sb, path, profile=profile)
