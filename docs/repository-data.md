# Repository data policy and history cleanup

Documentation, tests, fixtures, examples and PR descriptions use invented data.
Reserved example networks and domains represent endpoints; stable synthetic
identities represent actors. Runtime credentials, deployment addresses,
acceptance identities, database snapshots and operational receipts stay outside
Git. The tracked-data CI guard detects operational identifiers in repository
material; each PR must pass it alongside normal quality checks.

The current tracked material passes that guard. This is separate from historical
Git objects: correcting the current tree does not remove a value from an old
commit or an earlier pull-request diff.

A refreshed private mirror candidate at the PR #46 baseline was prepared and
checked across 178 source/rewrite revisions and 93 fetched refs. The already
sanitized current reference trees were unchanged, and the rewritten reachable
history passed the known-private-value check and Git object verification.
The candidate was not published. Private replacement literals, original refs,
rewritten objects and the detailed manifest remain outside this repository.

Publishing rewritten protected history needs a coordinated repository operation
and explicit approval. It changes commit IDs and requires branches/checkouts to
be reconciled. Hosting-provider pull-request refs and cached views may also need
separate removal; a successful force push alone cannot prove that all historical
copies have disappeared. Do not claim remote history has been purged while the
private candidate remains unpublished. Recheck the latest repository state and
prepare a concrete final publication plan before that operation.
