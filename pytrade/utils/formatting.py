import math


def format_bytes(n_: float) -> str:
    """Format a byte count as a human-readable string, e.g. 1536 -> '2KB'."""
    size = float(n_)
    if math.isnan(size):
        return "N/A"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size) < 1024:
            return f"{size:.0f}{unit}"
        size /= 1024
    return f"{size:.0f}PB"


def short_repr(obj, max_len=3, max_depth=2):
    if isinstance(obj, dict):
        N = len(obj)
        out = "{"
        for i, (k, v) in enumerate(obj.items()):
            out += f"'{k}': {short_repr(v, max_len=max_len)}"
            if i < N - 1:
                out += ", "
        out += "}"
    elif isinstance(obj, list):
        out = "["
        N = len(obj)
        for i, x in enumerate(obj):
            if i >= max_len:
                out += "..."
                break
            out += short_repr(x)
            if i < N - 1:
                out += ", "
        out += "]"
    else:
        out = repr(obj)
    return out
