# Support search and ticket state controls

[English](support-navigation.md) | [Русский](support-navigation.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

Status: PR #28 merged at `471e86b` after final head `3bb23c0` passed required CI,
Sonar and an OK gate with zero unresolved findings. Code revision `6bbb80a`
passed dedicated API/Desktop and restart acceptance. Production remains outside
this deployment.

Search uses the existing ticket directory semantics and the shared input
coordinator. It accepts a TGID, exact username, explicit `#ticket` number or
literal subject text. The current directory filter remains in effect. Results
retain the query, filter and keyset position through ticket history and Back;
Clear search removes only the query. There is no separate username registry.

The search prompt owns a fifteen-minute input context. Its origin is checked
inside the coordinator's transaction before the query is accepted. An old
prompt can close its own UI, but cannot cancel another current search or feature.
An invalid query retains input without changing the displayed directory.
Application reconstruction reloads the same context and return path.

Close ticket and Reopen ticket require a separate confirmation screen. They
are distinct from Close view, which only dismisses bot UI. The confirmation
retains the ticket ID, displayed revision, operation and source history context.
Back restores the source without changing the ticket. Current administrative
rights and owner scope are checked on each action, including after restart.

The existing domain repository performs the mutation. A newer reply invalidates
an older confirmation rather than being hidden by it. Conflict recovery shows
the current complete history and asks the actor to review it. Reopening retains
the one-active-ticket rule and the owner's actual cooldown; administrators keep
the existing domain exemption. No message is deleted or ticket ID replaced.

Composition returns named feature components for browsing, search, lifecycle
and recovery. Entry-action delegation is explicit; it does not add another
navigation store or input state machine. Features with no local mutable input
record can register without a cancellation hook. Snapshot-specific completion
still goes through the coordinator's ownership and Update ID guards.

## Verification

The initial integration passed 74 dispatcher/input/form regressions; 44 focused
search/lifecycle/presentation cases passed again after final extraction of ticket
controls. Required Python quality and Sonar checks passed on `6bbb80a`, with an
OK quality gate and zero unresolved findings. Repository data checks passed.

The dedicated runtime accepted a search started before a real service restart,
returned its exact ticket result and cleaned up the known prompt. Real callbacks
then reopened and closed that synthetic ticket through separate confirmations.
Returning to Directory retained the query. SQL verification confirmed one event
for each mutation, completed input and unchanged original messages/entities and
FAQ rows. No new schema migration or panel change was needed.

Initial startup encountered a Telegram connection reset during `getMe`; systemd
recovered on its first automatic restart. A later controlled restart used for
the input test started successfully. The transient failure is retained in private
operational evidence; it is not counted as a zero-restart initial deployment.
Mobile acceptance remains pending.
