from urllib.request import urlopen

URL = "https://status.fleet-ratchet.invalid/health"


def healthy():
    with urlopen(URL, timeout=5) as response:
        return response.status == 200
