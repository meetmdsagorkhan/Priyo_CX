# Open-source foundation assessment

Research date: 25 November 2026. Scope: the user's 34-module catalogue, own-company deployment, all listed channels, commercially operated service. Findings are based on first-party documentation and inspected pinned source, not vendor feature-count scores. This is an architecture assessment, not evidence that the product has passed production acceptance.

## Decision

Use **Zammad as the case-management and agent-workspace core**, with Priyo CX extensions for missing capabilities. No evaluated project demonstrably implements the complete catalogue. Zammad is the best fit for the combination of case lifecycle, access controls, customer portal, SLAs, multilingual knowledge, time accounting, and commercial operations. This is an engineering judgment from the evidence below, not a claim of universal superiority.

Do not implement a second ticketing database or put Chatwoot beside Zammad as a second agent inbox. Introduce a separate conversation component only if a working channel/continuity prototype proves it necessary; both case ownership and reply handling must remain unambiguous.

## Alternatives

| Candidate | Evidence-backed strengths | Material gap or tradeoff for Priyo CX | Decision |
| --- | --- | --- | --- |
| Zammad | Native case management, custom roles/groups, SLAs/calendars, triggers, scheduler, multilingual knowledge, customer portal, time accounting, API/webhooks; inspected 7.3.0 source | Live chat is not itself a persistent unified ticket timeline. Facebook channel docs describe feed posts/comments. Messenger, Instagram DMs, LINE, WeChat/WeCom, Discord, calling, journeys, workforce, and several advanced modules need extensions or integration validation. | Selected foundation |
| Chatwoot | Messaging-first shared inbox, live chat, email, WhatsApp/social, automations and reports in community edition | Current self-hosted comparison excludes roles/permissions, agent capacity, custom branding, voice, and Captain AI from Community; SLA and SSO require Enterprise. Those capabilities matter for this catalogue. | Best alternative if live conversation UX outweighs case depth and paid self-hosted licensing is accepted |
| Frappe Helpdesk | Native tickets, SLAs, assignment, portal, custom fields; Frappe's document framework is a credible path for business objects; telephony integrations documented | Helpdesk integration docs do not establish full native parity for the requested social channels. Separate Frappe ecosystem apps must be evaluated for media, permissions, delivery, and upgrade compatibility; an app listing is not end-to-end Helpdesk proof. | Strong alternative if deep ERPNext integration becomes the main requirement |
| FreeScout | Lightweight shared mailbox and a broad module catalogue | Workflows, API/webhooks, knowledge, custom fields and portal appear as separately offered modules; module integration and lifecycle would become a substantial part of the architecture. | Better fit for a simpler email-centric service |
| osTicket | Ticket filters, custom forms, SLA plans, collision avoidance, portal, linked tasks | Published capabilities are centered on conventional helpdesk workflows, not evidence of the full live messaging/AI catalogue. We would build much of the distinctive CX layer. | Not selected for this scope |
| Rocket.Chat | Real-time collaboration/omnichannel ecosystem | Official plan guidance places important production/governance capabilities in paid tiers; Starter omnichannel has active-contact limits. It is not a replacement for the catalogue's case lifecycle. | Not selected as the core |

## Critical findings

1. Zammad 7.3.0 was released **today, 25 November 2026**. It is a stable upstream release, but a newly released minor version still needs Priyo CX regression/staging qualification. Pin `7.3.0-0001`; never deploy `develop` or silently auto-upgrade `latest`. Recheck upstream advisories before production. The new release mentions a future AI chat assistant; do not count that roadmap feature as shipped.
2. Zammad's Facebook documentation covers posts and comments. It does not prove Messenger DM support. The channel matrix therefore separates them.
3. The native live-chat widget is agent/capacity dependent, with chat-to-ticket continuity requiring explicit implementation/acceptance. Calling and screen sharing are not established by a live-chat checkbox.
4. Zammad supports configurable AI providers, including external providers and local Ollama. Agent assistance is not equivalent to the full autonomous support agent, vision pipeline, QA lab, or AI Command Center.
5. A native article of type `note` can be private. An email marked `internal` can still send email. Extensions must use a non-delivery article type for internal notes, not rely on a visibility flag alone.
6. In 7.3.0 source, outbound webhooks include HMAC-SHA256 in `X-Hub-Signature-256`; prefer this over the simultaneously emitted SHA1 header. The bridge follows the actual source contract.
7. Documentation has differing hardware statements: the Docker installation page says at least 4 GB, while the dedicated hardware page gives 6 GB plus 4 GB for local Elasticsearch. Use capacity/load testing and the more conservative dedicated guidance, not the lowest number as a production promise. Production sizing is not constrained by this laptop.
8. A Zammad Organization represents customers/company context, not a tenant boundary for unrelated businesses. Start with one company deployment.

## Licensing and distribution

Zammad application and official Compose repository are AGPL-3.0. The license permits commercial use; applicable source, notice, distribution, and modified-network-service requirements still apply. Priyo CX source is maintained with AGPL-3.0 notices for the selected baseline. Do not assume that placing code behind an API automatically resolves the licensing status of a combined work. Preserve upstream attribution and provide the corresponding source for the shipped version as required. A future closed-source/SaaS distribution change requires a fresh licensing review. This technical implementation does not assert a legal conclusion about every possible distribution model.

## First-party sources

- [Zammad application source, pinned 7.3.0](https://github.com/zammad/zammad/tree/82bfbc21516adc3a57d85dc63e5119a9ab636618)
- [Official deployment source, pinned](https://github.com/zammad/zammad-docker-compose/tree/234c8b2a61bcb87a64bf15a2219ca4eed8cef385)
- [Zammad release history](https://zammad.com/en/product/releases/)
- [Zammad administration capabilities](https://admin-docs.zammad.org/en/latest/)
- [Facebook channel](https://admin-docs.zammad.org/en/latest/channels/facebook.html)
- [WhatsApp requirements](https://admin-docs.zammad.org/en/latest/channels/whatsapp/index.html) and [limitations](https://admin-docs.zammad.org/en/latest/channels/whatsapp/limitations.html)
- [Live chat](https://admin-docs.zammad.org/en/latest/channels/chat.html)
- [Knowledge base](https://admin-docs.zammad.org/en/latest/manage/knowledge-base.html)
- [AI providers](https://admin-docs.zammad.org/en/latest/ai/provider.html)
- [Article types and internal visibility](https://docs.zammad.org/en/latest/api/ticket/articles.html)
- [REST authentication](https://docs.zammad.org/en/latest/api/intro.html)
- [Signed-webhook source](https://github.com/zammad/zammad/blob/82bfbc21516adc3a57d85dc63e5119a9ab636618/lib/user_agent.rb)
- [Hardware](https://docs.zammad.org/en/latest/prerequisites/hardware.html), [Docker deployment](https://docs.zammad.org/en/latest/install/docker-compose.html), [backup/restore](https://docs.zammad.org/en/latest/appendix/backup-and-restore/docker-compose.html)
- [AGPL license](https://github.com/zammad/zammad/blob/7.3.0/LICENSE)
- [Chatwoot community scope](https://www.chatwoot.com/community), [self-hosted feature tiers](https://www.chatwoot.com/pricing/self-hosted-plans), [Captain self-hosted access](https://www.chatwoot.com/hc/user-guide/articles/1755284287-how-to-enable-captain-on-self_hosted-installations)
- [Frappe Helpdesk documentation](https://docs.frappe.io/helpdesk/installation), [routing](https://docs.frappe.io/helpdesk/ticket-routing), [SLA](https://docs.frappe.io/helpdesk/service-level-agreement), [source/license](https://github.com/frappe/helpdesk)
- [FreeScout modules](https://freescout.net/modules/)
- [osTicket features](https://osticket.com/features/)
- [Rocket.Chat plans](https://docs.rocket.chat/docs/our-plans), [omnichannel limits](https://docs.rocket.chat/v1/docs/omnichannel-faqs)

Documentation under `latest` can advance beyond the pinned application. Every integration acceptance test must run against the pinned image. Unknown means unverified, not missing forever and not supported today.
