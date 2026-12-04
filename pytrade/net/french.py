import io
import pandas as pd
import re
import requests
import zipfile


def get_data(url: str) -> pd.DataFrame:
    """
    Downloads data from Fama-French website.
    """
    resp = requests.get(url)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        fname = zf.namelist()[0]
        raw = zf.read(fname).decode("latin1")

    # Split into lines; find where numeric data starts
    lines = raw.strip().split("\n")
    data_lines = []
    header_idx = None
    date_digits = None  # 6 for monthly (YYYYMM), 8 for daily (YYYYMMDD)
    for i, line in enumerate(lines):
        stripped = line.strip()
        if date_digits is None:
            if re.match(r"^\d{8}\s*,", stripped):
                date_digits = 8
            elif re.match(r"^\d{6}\s*,", stripped):
                date_digits = 6
        if date_digits and re.match(rf"^\d{{{date_digits}}}\s*,", stripped):
            if header_idx is None:
                header_idx = i - 1  # previous non-blank line is the header
            data_lines.append(stripped)
        elif data_lines:
            # Stop at "Annual Factors" section or blank lines after data
            if stripped == "" or "annual" in stripped.lower():
                break

    # Reconstruct a clean CSV string
    # Get column names from header line
    header_line = lines[header_idx].strip() if header_idx and header_idx >= 0 else None
    if header_line:
        cols = [c.strip() for c in header_line.split(",")]
    else:
        cols = None

    csv_str = "\n".join(data_lines)
    df = pd.read_csv(io.StringIO(csv_str), header=None)

    # First column is the date
    df.iloc[:, 0] = df.iloc[:, 0].astype(str).str.strip()
    if date_digits == 8:
        df.index = pd.to_datetime(df.iloc[:, 0], format="%Y%m%d")
    else:
        df.index = pd.to_datetime(df.iloc[:, 0], format="%Y%m") + pd.offsets.MonthEnd(0)
    df = df.iloc[:, 1:]

    if cols and len(cols) == df.shape[1] + 1:
        df.columns = cols[1:]  # skip the unnamed date column
    elif cols and len(cols) == df.shape[1]:
        df.columns = cols

    # Clean column names
    df.columns = [c.strip() for c in df.columns]
    return df
