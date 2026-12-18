"""Run a synthetic UI sample on the current checkout and its reviewed predecessor."""

import argparse
import io
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from catalog_build import assemble, build, read
from content_history import BASE

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
BEFORE = (
    "tests/test_support_message_workflow.py::test_topic_and_message_create_one_ticket_only_after_submission",
    "tests/test_support_browser.py::test_shared_admin_home_opens_real_support_and_restores_the_same_source",
    "tests/test_subscription_browser.py::test_first_card_and_arrows_handle_seven_accesses_in_the_same_message",
    "tests/test_catalog_storefront.py::test_public_offer_lists_enabled_periods_and_reads_latest_native_terms",
    "tests/test_trial_ui.py::test_preview_is_readonly_and_confirmation_opens_shared_new_trial_card",
    "tests/test_accounts.py::test_both_histories_manual_authorization_and_profile_back",
    "tests/test_support_notice_open.py::test_owner_notice_does_not_inherit_the_recipients_global_administrator_role",
    "tests/test_menu_policy_runtime.py",
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=PROJECT)


def capture(directory, output, cases):
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(map(str, (directory / "src", directory, HERE)))
    env["SUI_CATALOG"] = str(output)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "catalog_capture",
            "-p",
            "no:cacheprovider",
            "-q",
            "--tb=short",
            *cases,
        ],
        cwd=directory,
        env=env,
        check=True,
    )
    return read(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    revision = git("rev-parse", "HEAD").decode().strip()
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Commit or restore tracked changes before recording a revision")
    current = HERE.joinpath("catalog_scenarios.txt").read_text().splitlines()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        old = root / "old"
        blob = git("archive", BASE, "src", "tests", "pyproject.toml", "resources")
        with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
            archive.extractall(old, filter="data")
        before = capture(old, root / "before.json", BEFORE)
        records = capture(PROJECT, root / "after.json", current)
        data = assemble(records, before, revision)
        if data["routes"] < 90 or sum("before" in v for v in records) < 15:
            raise ValueError("Incomplete feature or comparison coverage")
        roles = {v["role"] for v in records if v.get("step")}
        if roles != {"staff", "user"} or records[-1]["route"] != "admin.support.history":
            raise ValueError("Missing complete support walkthrough")
        if revision != git("rev-parse", "HEAD").decode().strip():
            raise ValueError("Checkout moved during capture")
        build(data, args.output)


if __name__ == "__main__":
    main()
