# API channel

The API channel lets one of Priyo's own systems (an app, a website, a shop) bring customer messages into Priyo Helpdesk and receive the agents' replies. It works like WhatsApp or Telegram, but your system plays the provider.

Local core only (`BRIDGE_CORE_BACKEND=local`), schema revision 10 or later.

## Set it up

1. Go to Setup › Channels › Messengers and API › **Add API channel**. Give it a name and a department.
2. Callback address (optional): an `https://` address of your system. Agent replies are posted there. Without it the channel only receives, and agents cannot reply in it.
3. Signing secret: leave it empty and Priyo makes one. It is **shown once**, right after the connection is added; store it in your system. To replace it, edit the connection and paste a new value.
4. Copy the **Receive address** (under the connection) into your system.
5. **Check connection** says whether the callback address is usable. It sends nothing.
6. **Switch on.** A switched-off API channel answers `409` and keeps nothing.

## Signature (both directions)

Every request carries two headers:

```
X-Priyo-Timestamp: 1766250000                       (Unix seconds)
X-Priyo-Signature: sha256=<hex HMAC-SHA256(secret, timestamp + "." + raw body)>
```

The HMAC is computed over the exact bytes of the body. Priyo refuses a request whose timestamp is more than 5 minutes from its own clock (no replays). Your system should check Priyo's replies the same way.

## Your system → Priyo (a customer message)

`POST <receive address>` with `Content-Type: application/json`:

```json
{
  "contact": {"id": "cust-42", "name": "Rina Akter", "email": "rina@example.com", "phone": "+8801711000042"},
  "message": {"id": "msg-9001", "text": "Where is my order?"}
}
```

- `contact.id` (required) is your system's id for the customer. Messages with the same contact id join the same conversation.
- `message.id` (required) is unique in your system. A repeated id is kept once, so you can safely send again after a timeout.
- `name`, `email` and `phone` are optional. A new contact joins an existing customer with the same email address (else the same phone number). Otherwise Priyo makes a new customer.
- Text only. The limit is 10000 characters.

Answers:

| Status | Meaning |
|---|---|
| `200 {"ok":true,"stored":1}` | Kept (`stored: 0` means this message id was already kept) |
| `401` | Bad or missing signature, or the timestamp is too old |
| `409` | The channel is switched off; nothing was kept |
| `422` | The body is not in the format above |
| `404` | Unknown receive address |

## Priyo → your system (an agent reply)

When an agent replies in the conversation, the worker posts to your callback address:

```json
{
  "event": "message.created",
  "contact": {"id": "cust-42"},
  "message": {"id": 118, "text": "It ships today.", "from": "agent", "created_at": "2026-12-20T14:38:00Z"},
  "ticket": {"id": 7}
}
```

It carries the same two signature headers plus `X-Priyo-Delivery: message:<id>`.

- Answer `2xx` once you have stored it. Optionally return `{"id": "<your id>"}`; Priyo keeps it as the provider id.
- Delivery: queued is not delivered. Priyo marks the reply **sent** only after a `2xx` answer.
- Priyo tries again only when nothing reached your system: no connection, or a `429` answer.
- A timeout after sending, or a `5xx` answer, is **uncertain**. Priyo never retries it automatically, because your system may already have it. An operator decides in Setup › Channels › Send log.
- `3xx` (redirects are not followed) and other `4xx` answers are failures.
- Priyo refuses callback addresses that are not `https://` or that resolve to private, local or reserved networks.
