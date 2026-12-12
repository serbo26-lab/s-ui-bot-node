# Support search and ticket state controls

Status: implementation in progress on `feat/support-search-lifecycle`.
It is not deployed; required checks and live acceptance remain pending.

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
