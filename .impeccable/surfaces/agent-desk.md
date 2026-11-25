# Agent support desk

Mode: Operate. Primary target: apps/workspace/src/TicketDesk.tsx. Related targets: App.tsx, Knowledge.tsx, Reports.tsx, desk.css, useModalPanel.ts. This contract extends the working ticket-first UI already in source. The user rejected the old operations-first UI and said, “I liked zohodesk most, because they have everything i wanted inn a signle dashboard.” They delegated implementation and asked to keep going; this is a workflow reference, not approval of a pixel copy.

## Direction contract

THESIS: Keep the queue, conversation, customer and next action together so agents can resolve a case without losing context.

OWN-WORLD: Blue actions, a navy utility rail, light navigation and white reading surfaces. Manrope headings and platform body text support repeated use in a bright office. Status always includes text.

STORY: Find the right queue, read the thread, check customer context, then reply privately or publicly with explicit visibility and dispatch feedback.

FIRST VIEWPORT: A compact product header over a slim rail, ticket views, queue, conversation and customer inspector. On phones, queue and conversation replace each other; customer details protect keyboard focus in an overlay. The composer stays available below a scrolling thread.

FORM: Seed exemption: existing-surface extension under new-work.md §3, “Extend an existing surface” (“No concept tournament”; “Never run the script for a local extension or a precisely specified narrow request”). No seed was rolled, and no pixel approval is claimed. Extend the established ticket-first implementation; no new identity selection. Desktop split panes and a phone conversation screen inherit the user's Zoho Desk workflow reference. New controls must represent actual supported behavior.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
