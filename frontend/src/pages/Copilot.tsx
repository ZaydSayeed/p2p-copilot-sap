import { Button, Link, Tab, TabContainer, Tag, Text, TextArea } from '@ui5/webcomponents-react'
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { post } from '../api'

interface PolicyReply {
  answer: string
  citations: string[]
  declined: boolean
  reason: string
  sources: { section: string; title: string; text: string; similarity: number }[]
}
interface AnalyticsReply {
  sql: string | null
  columns: string[]
  rows: (string | number | null)[][]
  explanation: string
  error: string | null
  attempts: number
}
type Turn =
  | { kind: 'user'; text: string }
  | { kind: 'policy'; reply: PolicyReply }
  | { kind: 'analytics'; reply: AnalyticsReply }
  | { kind: 'error'; text: string }

const SUGGESTIONS = {
  policy: [
    'Who can release a blocked invoice with $2,500 at risk?',
    'A supplier emailed new bank details. What should I do?',
    'What is the price tolerance per invoice line?',
  ],
  analytics: [
    'Which 5 suppliers have the most open exceptions?',
    'What is the total amount at risk on duplicate invoices?',
    'How many open exceptions are there of each type?',
  ],
}

function PolicyAnswer({ reply }: { reply: PolicyReply }) {
  const [shown, setShown] = useState<string | null>(null)
  return (
    <div className="bubble bot">
      <Text>{reply.answer}</Text>
      {reply.declined ? (
        <div style={{ marginTop: '0.5rem' }}><Tag design="Neutral" hideStateIcon>Not covered by the policy</Tag></div>
      ) : (
        <div style={{ marginTop: '0.5rem', display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
          {reply.sources.map((s) => (
            <Link key={s.section} onClick={() => setShown(shown === s.section ? null : s.section)}>
              Section {s.section}: {s.title}
            </Link>
          ))}
        </div>
      )}
      {shown && (
        <blockquote style={{ margin: '0.5rem 0 0', paddingLeft: '0.75rem', borderLeft: '3px solid var(--sapList_BorderColor)' }}>
          {reply.sources.find((s) => s.section === shown)?.text}
        </blockquote>
      )}
    </div>
  )
}

function AnalyticsAnswer({ reply }: { reply: AnalyticsReply }) {
  return (
    <div className="bubble bot">
      {reply.error ? (
        <Text>I could not answer that from the reporting data: {reply.error}</Text>
      ) : (
        <>
          <Text>{reply.explanation}</Text>
          <div style={{ overflowX: 'auto' }}>
            <table className="data-table">
              <thead><tr>{reply.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
              <tbody>
                {reply.rows.slice(0, 50).map((r, i) => (
                  <tr key={i}>{r.map((v, j) => <td key={j} className={typeof v === 'number' ? 'num' : ''}>{typeof v === 'number' ? v.toLocaleString('en-US') : v}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {reply.sql && (
        <details style={{ marginTop: '0.5rem' }}>
          <summary className="muted">Query that was run (read-only)</summary>
          <div className="sql">{reply.sql}</div>
        </details>
      )}
    </div>
  )
}

export default function Copilot() {
  const [mode, setMode] = useState<'policy' | 'analytics'>('policy')
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const ask = useMutation({
    mutationFn: async (q: string) =>
      mode === 'policy'
        ? ({ kind: 'policy', reply: await post<PolicyReply>('/api/copilot/policy', { question: q }) } as Turn)
        : ({ kind: 'analytics', reply: await post<AnalyticsReply>('/api/copilot/analytics', { question: q }) } as Turn),
    onSuccess: (turn) => setTurns((t) => [...t, turn]),
    onError: (e) => setTurns((t) => [...t, { kind: 'error', text: (e as Error).message }]),
  })
  const submit = (q: string) => {
    if (q.trim().length < 3 || ask.isPending) return
    setTurns((t) => [...t, { kind: 'user', text: q }])
    setQuestion('')
    ask.mutate(q)
  }

  return (
    <>
      <h1 className="page-title">Copilot</h1>
      <TabContainer
        onTabSelect={(e) => setMode(((e.detail.tab as HTMLElement).dataset.mode as 'policy' | 'analytics'))}
      >
        <Tab text="Ask the policy" data-mode="policy" selected={mode === 'policy'} />
        <Tab text="Ask the data" data-mode="analytics" selected={mode === 'analytics'} />
      </TabContainer>
      <p className="muted" style={{ maxWidth: '44rem' }}>
        {mode === 'policy'
          ? 'Answers come only from the AP and Procurement Policy, with the sections they rely on. Questions the policy does not cover are declined.'
          : 'Questions become a read-only SQL query over the reporting views. The query is shown with every answer so you can check it.'}
      </p>
      <div className="chat">
        {turns.map((t, i) =>
          t.kind === 'user' ? <div key={i} className="bubble user">{t.text}</div>
          : t.kind === 'policy' ? <PolicyAnswer key={i} reply={t.reply} />
          : t.kind === 'analytics' ? <AnalyticsAnswer key={i} reply={t.reply} />
          : <div key={i} className="bubble bot">The request failed: {t.text}</div>,
        )}
        {ask.isPending && <div className="bubble bot muted">IBM Granite is working on it...</div>}
        {turns.length === 0 && (
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            {SUGGESTIONS[mode].map((s) => <Button key={s} design="Transparent" onClick={() => submit(s)}>{s}</Button>)}
          </div>
        )}
        <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'flex-end' }}>
          <TextArea
            style={{ flex: 1 }}
            rows={2}
            placeholder={mode === 'policy' ? 'Ask about tolerances, release limits, fraud checks...' : 'Ask about invoices, exceptions, suppliers...'}
            value={question}
            onInput={(e) => setQuestion((e.target as unknown as { value: string }).value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(question) } }}
          />
          <Button design="Emphasized" onClick={() => submit(question)} disabled={ask.isPending}>Ask</Button>
        </div>
      </div>
    </>
  )
}
