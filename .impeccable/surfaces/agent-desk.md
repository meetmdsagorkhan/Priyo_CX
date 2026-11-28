# Agent support desk

Mode: Operate. Primary target: apps/workspace/src/TicketDesk.tsx. Related targets: App.tsx, Knowledge.tsx, Reports.tsx, desk.css, useModalPanel.ts. This contract extends the working ticket-first UI already in source. The user rejected the old operations-first UI and said, “I liked zohodesk most, because they have everything i wanted inn a signle dashboard.” They delegated implementation and asked to keep going; this is a workflow reference, not approval of a pixel copy.

## Direction contract

THESIS: Keep the queue, conversation, customer and next action together so agents can resolve a case without losing context.

OWN-WORLD: Blue actions, a navy utility rail, light navigation and white reading surfaces. Manrope headings and platform body text support repeated use in a bright office. Status always includes text.

STORY: Find the right queue, read the thread, check customer context, then reply privately or publicly with explicit visibility and dispatch feedback.

FIRST VIEWPORT: A compact product header over a slim rail, ticket views, queue, conversation and customer inspector. On phones, queue and conversation replace each other; customer details protect keyboard focus in an overlay. The composer stays available below a scrolling thread.

FORM: Seed exemption: existing-surface extension under new-work.md §3, “Extend an existing surface” (“No concept tournament”; “Never run the script for a local extension or a precisely specified narrow request”). No seed was rolled, and no pixel approval is claimed. Extend the established ticket-first implementation; no new identity selection. Desktop split panes and a phone conversation screen inherit the user's Zoho Desk workflow reference. New controls must represent actual supported behavior.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Public web reply extension —28 November

Operate extension of the approved evergreen conversation. Keep the existing rail, queue, timeline, inspector and shared controls. Add a labeled Web reply option only when native web capability is present (or to explain a saved web draft). Email and private notes remain explicit, separate choices. A private body, selected files or internal knowledge cannot cross into public mode; clear first. Saved public mode never silently changes channel. Public knowledge only in either public composer. Stored web replies use recorded language, not queued/delivered claims. Qualify desktop/390px/normal window, draft reload, private lock, files and interrupted-response recovery. Preserve DESIGN.md and tokens; finish with fresh scoped review.
