# Repository data policy

[English](data-handling.md) | [Русский](data-handling.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

Documentation, examples, resource seeds and tests contain invented data only.
Do not copy live Telegram updates, customer records, panel payloads, payments,
provider credentials, host inventories, logs or workstation paths into Git.
An operational identifier need not be a password to be excluded.

Use reserved example domains and TEST-NET addresses for samples. Test identities
are explicitly synthetic and are never inferred from a deployed account.
Application defaults must not identify a live bot or administrator. The test
prototype reads its independent identity guard from private environment settings,
then checks configuration, token identity and `getMe` before polling.

Live acceptance evidence in Git records the revision, scenario, client version
and result. Keep host addresses, usernames, TGIDs, exact deployment paths and
complete receipts in private operational storage outside the checkout. Do not
copy those details into PR descriptions, comments, CI inputs or artifacts.

CI runs `.github/scripts/check_repository_data.py`. It reports file, line and
category without echoing a rejected value. It checks operational IPs, non-example
hosts/emails, private workstation paths and unexpected long numeric identifiers.
Public documentation/provider origins are explicitly listed; additions need
review. This is a review aid, not proof that arbitrary prose is anonymized.

Correcting current files or a PR description does not erase older Git objects,
PR diffs or copies already fetched by other systems. Historical cleanup is a
separate operation: preserve a private recovery copy, inventory affected refs,
prepare a rewritten history and coordinate its publication and cached-reference
cleanup. Never describe a current-file correction as a complete history purge.
