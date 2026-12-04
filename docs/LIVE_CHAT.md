# Native website chat in Priyo CX

The agent workspace adds **Tickets → Live chat** as a channel filter of the unified inbox at `/priyo/workspace/#tickets?view=all&source=chat` (rendered by `LiveChatPanel.tsx` inside `TicketDesk.tsx`; the old separate `#tickets/chat` route redirects there). Chat sessions and messages remain native Zammad records. This is an extension of the ticket-first shell, not a second customer-message database.

## Agent operation

An agent needs both native `ticket.agent` and `chat.agent`, an active account, and configured native chat topic preferences. The initial HTTP capability check reuses the current cookie session. The browser then connects to the same-origin `/ws`, sends native cookie login and subscribes to chat status. Explicit availability controls determine whether the agent accepts new visitors. Accept-next uses the native agent-topic selection, without supplying an arbitrary topic ID.

Replies are public to the visitor. Text is escaped before the native HTML field and rendered as plain text in Priyo. There is no automatic message retry or offline write queue. A self-written native message event acknowledges storage; it does not prove the visitor read it. An unconfirmed reply stays blocked until the agent checks history and deliberately starts another message. Drafts and uncertain flags are scoped to the user in the browser tab. Reconnect reads active native sessions and does not replay replies. End-conversation requires a second explicit action.

Private notes, attachment dispatch, transcript conversion/linking to tickets, visitor identity merge, cross-channel history, typing/read status and production website/browser visitor reconnect still require implementation/qualification. The synthetic preview is clearly labelled and resets its chat sessions per connection; it does not prove production visitor continuity.

## Website installation

An administrator configures and enables native **Channels → Chat**, topics, allowed websites, staffing and concurrent session preferences. Test the actual website origin and capacity before publishing the widget. On the controlled website, use the official no-jQuery widget from the support origin:

```html
<script src="https://YOUR_SUPPORT_HOST/assets/chat/chat-no-jquery.min.js"></script>
<script>
  new ZammadChat({chatId: 1, host: 'https://YOUR_SUPPORT_HOST', flat: true});
</script>
```

Replace the host and topic ID with actual approved settings. Put the snippet before `</body>`. Do not insert it until the website, consent/privacy wording and native website restrictions are configured. The same public edge must forward `/ws` to the native WebSocket server; the Priyo Caddy fallback retains native nginx routing. Production HTTPS, DNS, domain configuration, website onboarding and browser acceptance are separate from a local protocol test.

## Qualification

`python scripts/test_native.py --with-chat` creates only an isolated random test project, enables one synthetic topic/agent and exercises native cookie WebSocket login, anonymous visitor queue, acceptance, two-way Bengali messages, acknowledgement/history and close/offline. It does not publish a website or contact a provider. It removes only its own project and volumes.

Observed 27 November 2026: the disposable native protocol test passed all listed steps plus visitor reconnect with two-message history, and removed only its own project/volumes. The preview browser is synthetic; the actual website widget still needs browser and production onboarding qualification.

The public widget and operator permission model are documented by [Zammad](https://admin-docs.zammad.org/en/latest/channels/chat.html). Protocol implementation is checked against pinned source commit `82bfbc21516adc3a57d85dc63e5119a9ab636618`, especially `lib/sessions/event/chat_*.rb`, `lib/sessions/event/login.rb`, `app/models/chat.rb` and `app/models/chat/session.rb`. Local optional source checkouts are research inputs, not runtime dependencies.
