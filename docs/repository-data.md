# Repository data policy and history cleanup

[English](repository-data.md) | [Русский](repository-data.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

Documentation, tests, fixtures, examples and PR descriptions use invented data.
Reserved example networks and domains represent endpoints; stable synthetic
identities represent actors. Runtime credentials, deployment addresses,
acceptance identities, database snapshots and operational receipts stay outside
Git. The tracked-data CI guard detects operational identifiers in repository
material; each PR must pass it alongside normal quality checks.

The current tracked material passes that guard. This is separate from historical
Git objects: correcting the current tree does not remove a value from an old
commit or an earlier pull-request diff.

A refreshed private mirror candidate at the PR #73 application baseline was
checked across 279 source/rewrite revisions and 147 fetched refs. The five
protected current trees, including main, runtime, lifecycle, support and the
privacy fix, were unchanged. Archived
branch heads containing old private data are rewritten as part of cleanup. The
rewritten reachable history passed the known-private-value scan and Git object
verification. An independent scan against the current tracked-data policy
checked 1,481 unique historical text blobs with no findings. A separate
original-history bundle was verified before preparing the publication plan.
It identifies 74 writable refs and 73 hosting-owned pull refs requiring separate
handling. The candidate was not published. Later commits require a fresh freeze
and ref comparison before publication. Replacement literals,
original refs, rewritten objects and detailed manifests remain outside Git.

Publishing rewritten protected history needs a coordinated repository operation
and explicit approval. It changes commit IDs and requires branches/checkouts to
be reconciled. Hosting-provider pull-request refs and cached views may also need
separate removal; a successful force push alone cannot prove that all historical
copies have disappeared. Do not claim remote history has been purged while the
private candidate remains unpublished. Recheck the latest repository state and
prepare a concrete final publication plan before that operation.
