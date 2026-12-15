"""Repository privacy checks use synthetic negative fixtures and never print values."""

import runpy
from pathlib import Path

CHECKER = runpy.run_path(
    str(Path(__file__).parents[1] / ".github/scripts/check_repository_data.py")
)


def test_reserved_examples_and_public_api_references_are_allowed():
    value = "\n".join(
        (
            "https://panel.example.test https://core.telegram.org/bots/api",
            "https://docs.aiohttp.org/en/stable/web_advanced.html",
            "192.0.2.1 198.51.100.2 203.0.113.3 2001:db8::1 ::1 127.0.0.1 0.0.0.0",
            "owner@example.test 123456789 987654321 000000000000",
        )
    )
    assert CHECKER["inspect_text"](value) == []


def test_http_documentation_allowance_does_not_allow_arbitrary_subdomains():
    assert CHECKER["example_host"]("docs.aiohttp.org")
    assert not CHECKER["example_host"]("private.aiohttp" + ".org")


def test_fixed_json_precision_fixture_does_not_allow_neighboring_numeric_identities():
    assert CHECKER["inspect_text"](str(2**53 + 1)) == []
    assert (1, "non-fixture long numeric identifier") in CHECKER["inspect_text"](str(2**53 + 3))


def test_non_example_operational_fields_are_reported_without_echoing_the_value(capsys):
    # Construct fictional negative input; do not commit a routable deployment target.
    address = ".".join(map(str, (240, 0, 0, 1)))
    host = "fictional-infrastructure" + ".top"
    email = "operator" + "@fictional-infrastructure.lan"
    workstation = "C:" + "/Users/Example/project"
    identifier = str(10**10 + 7)
    findings = CHECKER["inspect_text"]("\n".join((address, host, email, workstation, identifier)))
    assert (1, "non-example IP address") in findings
    assert (2, "non-example hostname") in findings
    assert (3, "non-example email address") in findings
    assert (4, "private workstation path") in findings
    assert (5, "non-fixture long numeric identifier") in findings
    assert capsys.readouterr().out == ""


def test_url_and_ipv6_checks_handle_invalid_fixtures_without_skipping_real_findings():
    address = ":".join(("4000", "", "1"))
    host = "fictional-infrastructure" + ".lan"
    findings = CHECKER["inspect_text"](f"https://{host}/\n{address}\nhttps://[invalid\n1.2.999.4")
    assert (1, "non-example URL host") in findings
    assert (2, "non-example IP address") in findings
    assert not any(number in {3, 4} for number, _ in findings)
