# Embeddable Priyo CX support widget

Priyo Dashboard and the Priyo website can share one support widget. It covers live chat, signed-in ticket creation, and search and reading of public help articles in the panel. Customers can stay on the page hosting the widget.

The benchmark for the combined support panel is the [Zoho Desk ASAP Help Widget](https://help.zoho.com/portal/en/kb/desk/self-service/asap/articles/setting-up-the-asap-help-widget-on-the-web). Chat and branding follow the workflows in the [SalesIQ visitor widget](https://help.zoho.com/portal/en/kb/salesiq-2-0/for-administrators/setup-brand/articles/personalize) and its [Zoho Desk integration](https://help.zoho.com/portal/en/kb/desk/support-channels/chat/articles/setting-up-live-chat-using-zoho-salesiq-integration). Priyo uses its existing visual system and the existing ticket, chat, and knowledge services.

## Set up and install

1. Open **Support widget** in the administrator rail. Enter the exact HTTPS origins for the dashboard and website. The panel's frame policy only permits those origins and the support application's own origin.
2. Set panel and launcher copy, action labels, colors, font, text size, corners, and left or right placement. Use the preview to check readability. Select the staffed native chat topic and published knowledge base and language. Enable the ticket action for signed-in customers.
3. Publish and copy the install script to each host page. The script loads only from the support origin. A compatible host content-security policy must allow the same origin in its script and frame rules.

```html
<script src="https://YOUR_SUPPORT_HOST/priyo/workspace/widget.js" defer></script>
```

The presentation settings apply when the host page reloads. Public help search and article reads use guest access and only the standard published Help Center paths. The full Help Center link is available for content such as images and attachments. Staff-only and draft articles remain behind the native publication checks. Live chat connects to the native chat topic. Configure the topic to allow the support application's origin, which is where the embedded client runs, and keep the website origins in the widget allowlist.

The ticket action uses the native customer session and current department policy. It supports versioned issue forms, scanned attachments and saved-result recovery. The widget retains the same panel while opening native sign-in in a separate tab when needed. Cross-site cookies can require storage access or the same compact ticket form in a new tab. The actual Priyo Dashboard SSO or reverse proxy still needs to be connected and tested in staging. No dashboard or website installation is in this repository. Guest website ticket intake, uploaded brand assets, custom stylesheets, and separate themes per website remain open.

Local preview uses synthetic chat, articles and customer sessions. Native and browser checks use disposable or synthetic data. Live agent staffing, production host policy and the actual dashboard account handoff need staging acceptance.
