# User FAQ browser

The FAQ menu and `/faq` open the SQL FAQ tree. The dedicated test runtime
restricts this feature to its configured acceptance administrators, using the
same bot identity guard and polling process as the prototype. It does not
start another process or use a production token. A fresh FAQ remains empty;
the only fallback is the SQL empty-state message, not historical instructions.

## Current content and navigation

Each screen reads the current page and visible children. Section IDs are stable,
but their text, title and enabled ancestors are rechecked when a button is
pressed. URL children become direct URL buttons. Child lists are paginated
independently of article text. Long formatted articles use the shared UTF-16
splitter and retain the full text/entities across text pages. If content shrinks
after publication, obsolete page indices are clamped to the current last page.

Transitions edit the current Telegram message. Back restores the actual prior
FAQ screen and its selected list page. A separate root action returns to the
FAQ root. The external-origin hook receives the original persisted view and
the current message ID, so a real subscription/profile feature can restore
its own current data rather than a second FAQ-owned copy. That integration is
tested through the hook; the new subscription application is not implemented
by this PR. Existing explicitly synthetic prototype help remains a separate
demonstration until the subscription feature adopts the shared navigator.

Expired, foreign, replaced, hidden or removed targets show the SQL stale-view
alert and leave a recoverable menu entry. Close invalidates the current view
and removes that card; if Telegram refuses deletion, its controls are removed.
Closing a card does not clear the FAQ or change an order/subscription.

## Shared screen publication

`ScreenPublisher` supplies one current navigation binding per message.
New cards are sent without active controls, bound to their returned message ID,
then receive controls. Replacements bind the new context before external I/O,
so an unknown edit outcome cannot leave earlier buttons current. Failed sends
do not trigger a blind second message. Unpublished contexts expire normally.

Plain documents use native Rich Messages. Formatted documents preserve native
entities through ordinary message text. Both can be edited in place through
`editMessageText`; its documented rich-message parameter is supported by the
pinned aiogram version. A native-format rejection falls back to entity text.
Only the specific unchanged-message response is accepted as an idempotent edit;
other failures propagate. Reply markup is attached only after the body update.

`ActorLocks` serializes an actor's complete read/edit/close sequence, including
Telegram I/O, and releases cancelled waiters without retaining idle lock entries.
Every feature sharing editable messages must use the same lock pool in the
composition root. The prototype's other synthetic routes have not adopted this
screen lifecycle and must not be treated as production navigation.

The publisher is intentionally a Telegram boundary. Feature repositories and
commercial rules remain framework-independent. Routes must validate both saved
parameters and present access; callback references do not authorize mutations.

## Verification

Tests exercise real SQL repositories, view building, navigation and a mocked
Telegram transport together: empty FAQ, current rename/visibility, pagination,
full long-article reading, replayed controls, contextual return after reopening
the controller, closure, foreign actors/messages, role removal, SQL labels,
unknown routes and ambiguous network outcomes. Separate checks cover cancelled
lock waiters, body-size/URL-or-action invariants and native edit fallback.

Live API/Desktop acceptance of this application revision is recorded separately
before merge. Administrator editing, route assignment UI, a production import,
global menu controls and the full subscription-origin workflow remain pending.

## Live acceptance, 2026-12-12

Revision `b8056cda99a40b5cd50d4658a046da6d8832d1ed` passed CI and Sonar with
zero open issues and was deployed only to the designated test host. The test
bot remained active with zero automatic restarts. Deployment verified that
the test panel process and binary were unchanged.

Telegram Desktop 7.5.2, light theme, was inspected at a 1,088-by-856 window:

- The real menu opened the intentionally empty SQL FAQ and its Close control.
- A synthetic twelve-entry root displayed child-list pagination and URL children.
- Opening a section and returning restored the second child-list page.
- The service was restarted with that section open; its existing Back control
  still restored page two after restart.
- All section transitions and paging retained message ID 405.
- A nested article displayed bold text, a text-link entity and a Python code block.
- Its separate root action returned to the FAQ root.

The real Bot API then closed both test FAQ cards, confirmed deletion of both
messages and rejected their invalidated navigation references. Close was
tested through the API, not through desktop automation. The fixture cleanup
checked its full set of IDs and expected FAQ revision before clearing only
the synthetic data. The root is empty again. No production token or data was
used. Android/iOS, enlarged text, editor and full subscription-origin acceptance
remain outstanding; the recorded Desktop result does not imply those checks.
