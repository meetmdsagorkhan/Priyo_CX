// Timeline message body (D38): line breaks, paragraph breaks and list
// lines from the bridge's body_text are preserved (white-space:pre-wrap
// via .message-body), never collapsed into one paragraph. Bangla text
// is tagged lang="bn" so shaping/font fallback is correct.
const BANGLA = /[\u0980-\u09FF]/

export default function MessageBody({ body, mergedFrom }: {
  body: string
  mergedFrom?: { ticket_id: number; number?: string | null } | null
}) {
  return (
    <p className="message-body" lang={BANGLA.test(body) ? 'bn' : undefined}>
      {mergedFrom ? (
        <span className="message-merged-from">
          From merged ticket #{mergedFrom.number || mergedFrom.ticket_id}
          {'\n'}
        </span>
      ) : null}
      {body}
    </p>
  )
}
