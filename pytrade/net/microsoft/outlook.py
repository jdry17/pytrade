import os
import re
from datetime import datetime, timezone
from typing import Optional, Union, List

import msal
import requests

TOKEN_CACHE_FILE = "token_cache.bin"
GRAPH_BASE = "https://graph.microsoft.com/v1.0"

GRAPH_URL = "https://graph.microsoft.com/v1.0"

TIMEOUT = 60


def get_access_token(client_id: str, authority: str, secret: str):
    # returns an app token not a user token
    app = msal.ConfidentialClientApplication(
        client_id,
        authority=authority,
        client_credential=secret,
    )
    result = app.acquire_token_for_client(scopes=[
        "https://graph.microsoft.com/.default"])
    if "access_token" not in result:
        raise RuntimeError(f"Auth failed: {result}")
    return result["access_token"]


def get_emails(mailbox, token, *, top: Optional[int] = 10, start_time: datetime = None):
    headers = {"Authorization": f"Bearer {token}"}
    params = {
        "$orderby": "receivedDateTime desc",
        "$select": "sender,toRecipients,body,receivedDateTime,isRead",
    }
    if top is not None:
        params["$top"] = top
    if start_time:
        start_time = start_time.astimezone(timezone.utc).isoformat()
        params["$filter"] = f"receivedDateTime ge {start_time}"

    r = requests.get(
        f"{GRAPH_BASE}/users/{mailbox}/mailFolders/Inbox/messages",
        headers=headers,
        params=params,
    )
    r.raise_for_status()
    return r.json()["value"]


# TODO: don't think below will work after updating get_access_token to return
#  an app token not user token
def send_email(
        token: str,
        to: Union[str, List[str]],
        subject: str,
        message: str,
        *,
        content_type: str = "Text",
):
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    if isinstance(to, str):
        to = [to]
    payload = {
        "message": {
            "subject": subject,
            "body": {
                "contentType": content_type,
                "content": message,
            },
            "toRecipients": [
                {"emailAddress": {"address": addr}} for addr in to
            ],
        }
    }
    r = requests.post(
        f"{GRAPH_BASE}/me/sendMail",
        headers=headers,
        json=payload,
    )
    r.raise_for_status()
