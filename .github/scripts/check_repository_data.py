"""Reject operational data in tracked documentation, examples and test fixtures."""

import ipaddress
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

EXAMPLE_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
)
PUBLIC_REFERENCES = frozenset(
    {
        "github.com",
        "raw.githubusercontent.com",
        "core.telegram.org",
        "telegram.org",
        "api.telegram.org",
        "sonarcloud.io",
        "api.sonarcloud.io",
        "pypi.org",
        "files.pythonhosted.org",
        "json-schema.org",
        "spec.openapis.org",
        "docs.python.org",
        "docs.aiogram.dev",
        "docs.aiohttp.org",
        "docs.pydantic.dev",
        "api.platega.io",
        "docs.platega.com",
    }
)
# Fixed invented identifiers and the exact 2**53 + 1 JSON precision fixture.
# This permits no numeric range and no additional operational identity.
SYNTHETIC_NUMERIC_VALUES = frozenset({"123456789", "987654321", str(2**53 + 1)})
IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
IPV6 = re.compile(r"(?<![\w:])[0-9a-fA-F]*:[0-9a-fA-F:]+(?![\w:])")
HOST = re.compile(
    r"(?<![\w.-])(?:[a-zA-Z0-9-]+\.)+"
    r"(?:com|net|org|io|top|ru|info|xyz|site|online|cloud|app|dev)(?![\w.-])"
)
URL = re.compile(r"https?://(?:[A-Za-z0-9._~%+:@-]+|\[[0-9a-fA-F:]+\])(?::[0-9]+)?", re.I)
EMAIL = re.compile(r"[A-Z0-9._%+-]+@([A-Z0-9.-]+\.[A-Z]{2,})", re.I)
LONG_ID = re.compile(r"(?<!\w)\d{8,16}(?!\w)")
WORKSTATION = re.compile(r"[A-Z]:[/\\](?:Users|Codex)(?:[/\\]|\b)", re.I)


def example_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return True  # Non-address strings, including package versions, are not operational IPs.
    return (
        address.is_loopback
        or address.is_unspecified
        or any(
            address.version == network.version and address in network
            for network in EXAMPLE_NETWORKS
        )
    )


def example_host(value: str) -> bool:
    hostname = value.lower().rstrip(".")
    if hostname in PUBLIC_REFERENCES or hostname == "localhost":
        return True
    if any(
        hostname == suffix or hostname.endswith("." + suffix)
        for suffix in (
            "example",
            "test",
            "invalid",
            "localhost",
            "example.com",
            "example.net",
            "example.org",
        )
    ):
        return True
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        return False
    return example_address(hostname)


def non_example_url(line: str) -> bool:
    for match in URL.finditer(line):
        try:
            hostname = urlsplit(match.group()).hostname
        except ValueError:
            continue  # Malformed URL fixtures are validated by their own parser tests.
        if hostname and not example_host(hostname):
            return True
    return False


def line_findings(line: str) -> list[str]:
    checks = {
        "private workstation path": bool(WORKSTATION.search(line)),
        "non-example IP address": any(
            not example_address(match.group())
            for pattern in (IPV4, IPV6)
            for match in pattern.finditer(line)
        ),
        "non-example hostname": any(
            not example_host(match.group()) for match in HOST.finditer(line)
        ),
        "non-example email address": any(
            not example_host(match.group(1)) for match in EMAIL.finditer(line)
        ),
        "non-example URL host": non_example_url(line),
        "non-fixture long numeric identifier": any(
            match.group() not in SYNTHETIC_NUMERIC_VALUES and set(match.group()) != {"0"}
            for match in LONG_ID.finditer(line)
        ),
    }
    return [category for category, failed in checks.items() if failed]


def inspect_text(text: str) -> list[tuple[int, str]]:
    return [
        (number, category)
        for number, line in enumerate(text.splitlines(), 1)
        for category in line_findings(line)
    ]


def eligible(path: Path) -> bool:
    return path.suffix in {
        ".md",
        ".py",
        ".json",
        ".toml",
        ".yaml",
        ".yml",
        ".example",
        ".txt",
        ".csv",
        ".sql",
    }


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    failed = False
    for name in filter(None, names):
        path = root / name
        if not eligible(path):
            continue
        for number, category in inspect_text(path.read_text(encoding="utf-8")):
            print(f"{name}:{number}: {category}")  # Never echo the rejected value or source line.
            failed = True
    if not failed:
        print("Repository examples and fixtures contain no detected operational identifiers")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
