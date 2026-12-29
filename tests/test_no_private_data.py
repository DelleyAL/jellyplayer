"""The repository is public: no address of a home network and no personal e-mail in it."""

import ipaddress
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IP = re.compile(r"(?<![\w.])(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?![\w.])")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
DOCUMENTATION = ipaddress.ip_network("192.0.2.0/24")  # addresses meant for examples (RFC 5737)
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def tracked_texts() -> list[tuple[str, str]]:
    names = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    out = []
    for name in filter(None, names):
        path = ROOT / name
        if not path.is_file() or path == Path(__file__).resolve():  # its own examples
            continue
        try:
            out.append((name, path.read_text(encoding="utf-8")))
        except UnicodeDecodeError:
            continue  # images, jar
    return out


def is_home_address(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False  # a version number such as 1.9.0.1
    if ip in DOCUMENTATION or ip.is_loopback or ip.is_unspecified:
        return False
    return ip.is_private or ip in TAILSCALE


def test_no_home_network_address() -> None:
    found = [(n, ip) for n, t in tracked_texts() for ip in IP.findall(t) if is_home_address(ip)]
    assert not found, "adresses privées (utiliser 192.0.2.x ou un repère) : " + repr(found)


def test_only_noreply_emails() -> None:
    found = [
        (n, e)
        for n, t in tracked_texts()
        for e in EMAIL.findall(t)
        if "noreply" not in e and not e.endswith(("example.com", "example.org"))
    ]
    assert not found, "e-mails : " + repr(found)


def test_the_check_sees_home_addresses() -> None:
    assert is_home_address("192.0.2.99") and is_home_address("100.101.102.103")
    assert not is_home_address("192.0.2.10") and not is_home_address("127.0.0.1")
