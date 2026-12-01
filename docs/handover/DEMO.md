# Priyo CX demo

Priyo CX brings customer support into one internal workspace. Customers can find answers, chat with support or submit a request from the Priyo site or dashboard. Staff can handle those conversations with the customer history and support tools in the same workspace.

## Set up

Start the synthetic bridge using [Dev setup](DEV_SETUP.md#5-start-the-synthetic-preview). In the frontend terminal, build and serve the assets at the demo address.

```sh
cd apps/workspace
npm run build
npm exec -- vite preview --host 127.0.0.1 --port 5173 --strictPort
```

Use a regular browser window for staff and a separate browser profile or private window for the customer. The two sample roles share a cookie within the same browser profile. Keep both windows on `127.0.0.1`.

- [Staff workspace](http://127.0.0.1:5173/priyo/workspace/#tickets). Select **Open sample workspace** if prompted.
- [Customer dashboard with the embedded widget](http://127.0.0.1:5173/priyo/cx/preview/widget). Select **Support** in the lower right.

## Walkthrough

1. In **Tickets**, open sample ticket **#10430**. Show the conversation, the distinction between public replies and private notes, and the customer and assignment details beside the thread.
2. Open **Operations** and show the sample **SLA policies**, **Routing rules**, and **Macros**. Open [Support widget settings](http://127.0.0.1:5173/priyo/workspace/#widget-admin) to show the branding, enabled actions, website origins, and install snippet.
3. In the customer widget, choose **Help articles**, search for `payment`, and open **Checking a delayed payment confirmation**. The customer can read the answer inside the widget.
4. In the widget, choose **Live chat**, select **Start chat**, and send a message to see the canned reply. In the [staff Live chat view](http://127.0.0.1:5173/priyo/workspace/#tickets/chat), select **Accept new chats**, then **Accept next conversation** to show how staff respond. The preview provides independent sample conversations for the two chat screens.
5. In the widget, choose **Create a ticket** and **Use sample customer**. Select **Customer support** if prompted, enter a subject such as `Demo delayed payment confirmation`, add a short description, and submit the request. Return to the staff ticket queue and search for that subject or the ticket number shown in the confirmation.

## Software-team handover

Share the [handover package](README.md) and [continuation roadmap](CONTINUATION_ROADMAP.md). The demo runs on a disposable synthetic database and a local Zammad stub. Restarting the preview resets it.

Staging work includes configuring the actual dashboard or website origin and sign-in, staffing the native chat topic, qualifying provider delivery, and validating deployment, migrations and recovery. Track the rest of the product through the [requirements register](../REQUIREMENTS.json) and [known issues](KNOWN_ISSUES.md).
