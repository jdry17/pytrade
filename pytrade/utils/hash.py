import json
import hashlib

def get_hash(d: dict, n: int = 12) -> str:
    encoded = json.dumps(d, sort_keys=True).encode()
    return hashlib.sha256(encoded).hexdigest()[:n]