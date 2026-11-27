# Modern workspace research — 27 November 2026

## User direction

Preserve one internal Priyo System app, Zammad/FastAPI/React architecture, all 34 modules/568 catalogue requirements and channels. Add all software capabilities of Zoho Desk's highest published tier as a parity benchmark. The user rejected the current dated-looking interface/colors and requested competitor research. Current DESIGN.md is incumbent evidence, not approval to keep its world. Existing code stays functional while a replacement is made reviewable.

## Primary references inspected

| Product | Evidence | Implication for Priyo (design judgment) |
| --- | --- | --- |
| Zoho Desk | [Live edition comparison](https://www.zoho.com/desk/pricing-comparison.html); [Workstation documentation and Modern layout image](https://help.zoho.com/portal/en/kb/desk/organization-settings/personal-settings/articles/personalize-ticket-detail-view-with-workstation) | Preserve broad capability access; use labeled actions and adjustable context density. A unified workspace needs usable information hierarchy. |
| Intercom | [Inbox documentation](https://www.intercom.com/help/en/articles/6258745-the-inbox-explained), including published command-menu screenshot; [product page](https://www.intercom.com/helpdesk/inbox) | Conversation remains the focal area; filters, command search and contextual tools should reduce repeated navigation. Keep selection and destructive actions unmistakable. |
| Zendesk | [Agent Workspace documentation and sample ticket](https://support.zendesk.com/hc/en-us/articles/4408821259930-About-the-Zendesk-Agent-Workspace) | Keep native channel work, customer history, related records and knowledge beside the case. Preserve explicit internal/public composer states. |
| Crisp | [Inbox guide](https://help.crisp.chat/en/article/getting-started-with-the-crisp-inbox-1a9mi26/); [official redesign post and table screenshot](https://crisp.chat/en/blog/april-2025-product-update/) | Make status, assignment and recency scannable. Compact, consistent rows can support high volume without shrinking controls or text. |

These were public documentation/screenshots, not authenticated hands-on tests of paid accounts. The Crisp redesign screenshot is dated 2025; the current guide corroborates the ongoing inbox model. Zoho's Modern reference image is a layout skeleton, so it establishes placement rather than populated content quality. A marketing page's decorative background is not a recommendation for the working app.

## Edition ambiguity to preserve

The live browser comparison exposed Free/Express/Standard/Professional/Enterprise, with Enterprise the highest visible edition. The crawler also extracted an Ultimate column from the same URL. Hidden/pre-release markup does not establish a publicly available subscription. Enterprise is the verified visible benchmark; track the Ultimate discrepancy separately and recheck before freezing parity. Zoho CRM Ultimate is a different product and must not be mistaken for Zoho Desk. Prices and agent-count caps are not our architecture limits.

## Capability reconciliation work

The original REQUIREMENTS.json stays intact. Add a separate traceability layer linking each verified top-tier software capability to original requirement IDs, implementation paths, configuration dependencies and acceptance evidence. Initial families to reconcile: ticket lifecycle and collaboration; agent tools; channel continuity; portals/knowledge/community; automation/routing/SLAs; guided flows; AI assistance; analytics; customization/custom records; access/security/audit; mobile/SDKs; integrations and sandbox. This family inventory is not a completed line-by-line parity audit.

Vendor staffing services and licences are not software that can be recreated inside a dashboard. External channel/AI/telephony services still need authorized accounts and live acceptance; navigation alone does not implement a capability. Preserve our broader catalogue even where it exceeds the vendor comparison.

## Current interface diagnosis (our own assessment)

The incumbent repeats top navigation and rail links, uses a large uninterrupted dark rail, mixes operations-era styling with the desk, and gives many fields equal visual weight. Customer pages are sparse while ticket details can become crowded. This makes the app feel assembled rather than coherent. Changing a primary hex color will not resolve those relationships.

The replacement should establish one navigation hierarchy, a deliberate reading scale, balanced working density, consistent controls and spacing, clear channel/priority/status semantics, and a conversation composer with obvious visibility. Context should collapse predictably on smaller screens. Light, dark and system themes are product preferences to implement with contrast validation, not a claim that a dark screenshot alone is modern.

## Design decision being prepared

Three code-led first-viewport studies compare a cool slate workspace, a calm teal editorial workspace and a graphite workspace. They use the same synthetic case and familiar support controls. These are reviewable direction studies, not implemented features or a production workspace. They retain the required Tickets/Customers/Knowledge/Operations/Reports structure. Source direction seed: seed:24c0fb2ba24b8a56. DESIGN.md/sidecar remain untouched until the replacement direction is resolved.

## User correction after the first studies

The user rejected Cool Slate, Calm Teal and Graphite as still too classic and explicitly requested a unique modern/new-age interface. These concepts are not approved and must not be implemented or returned under new names. A second study set was prepared as metadata but never completed or shown; it is superseded. Bolder studies now change spatial composition, type scale, navigation emphasis and working density as well as color. Current seed: seed:1b0138536810ecac. Direction remains pending.

Additional primary research: [Linear’s March 2026 UI refresh](https://linear.app/now/behind-the-latest-design-refresh) emphasizes stable action placement and reduced competing visual weight; [Front’s current inbox](https://help.front.com/en/articles/3889728) uses collapsible navigation and clearer conversation scope; [Attio’s actual working system](https://attio.com/blog/the-system-that-runs-our-gtm) emphasizes customer context across related workflows. These are comparison evidence, not an instruction to clone their interfaces.
