import { AnalyticalTable, Input, Option, Select, Toolbar } from '@ui5/webcomponents-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type AuditEvent } from '../api'
import { ACTION_LABEL, dateTime, label, usd } from '../format'
import { LoadError, Loading } from './common'

function describe(ev: AuditEvent): string {
  const p = ev.payload as Record<string, unknown>
  switch (ev.action) {
    case 'invoice.blocked':
      return `Block ${p.payment_block}: ${((p.codes as string[]) ?? []).map(label).join(', ')}, ${usd(p.amount_at_risk as string)} at risk`
    case 'invoice.released':
    case 'invoice.rejected':
      return `${ev.note ?? ''} (as ${String(p.role).replace('_', ' ')})`
    case 'invoice.release_denied':
      return `Release refused: ${p.reason}. Reason given: ${ev.note ?? ''}`
    case 'ai.recommendation':
      return `Recommended: ${ACTION_LABEL[p.recommended_action as string] ?? p.recommended_action}` +
        (p.ai_generated ? '' : ' (rule-based fallback)') + `, requested by ${p.requested_by}`
    case 'matching.run':
      return `${p.invoices} invoices matched: ${p.posted} posted, ${p.blocked} blocked`
    default:
      return ev.note ?? JSON.stringify(p)
  }
}

const ACTIONS = ['', 'invoice.blocked', 'invoice.released', 'invoice.rejected', 'invoice.release_denied', 'ai.recommendation', 'matching.run']

export default function Audit() {
  const navigate = useNavigate()
  const [action, setAction] = useState('')
  const [entity, setEntity] = useState('')
  const params = new URLSearchParams({ limit: '500', ...(action && { action }), ...(entity && { entity_id: entity }) })
  const { data, error, isLoading } = useQuery({
    queryKey: ['audit', action, entity],
    queryFn: () => api<AuditEvent[]>(`/api/audit?${params}`),
  })
  const columns = [
    { Header: 'When', accessor: 'occurred_at', width: 190, Cell: ({ value }: { value: string }) => dateTime(value) },
    { Header: 'Who', accessor: 'actor', width: 200 },
    { Header: 'Action', accessor: 'action', width: 160 },
    { Header: 'Document', accessor: 'entity_id', width: 140 },
    {
      Header: 'Details', accessor: 'payload',
      Cell: ({ row }: { row: { original: AuditEvent } }) => describe(row.original),
    },
  ]
  return (
    <>
      <h1 className="page-title">Audit log</h1>
      <p className="muted" style={{ maxWidth: '44rem' }}>
        Every block, release, rejection and AI recommendation, newest first. The log is
        append-only: the database rejects any change or deletion.
      </p>
      <Toolbar>
        <Select accessibleName="Action" onChange={(e) => setAction((e.detail.selectedOption as HTMLElement).dataset.key ?? '')}>
          {ACTIONS.map((a) => <Option key={a} data-key={a} selected={a === action}>{a || 'All actions'}</Option>)}
        </Select>
        <Input
          placeholder="Document, e.g. 5105600031/2026"
          value={entity}
          onChange={(e) => setEntity((e.target as unknown as { value: string }).value.trim())}
        />
      </Toolbar>
      {isLoading ? <Loading /> : error ? <LoadError error={error} /> : (
        <AnalyticalTable
          data={data ?? []}
          columns={columns as never}
          visibleRows={20}
          onRowClick={(e) => {
            const ev = (e.detail.row as unknown as { original: AuditEvent }).original
            if (ev.entity_id?.includes('/')) navigate(`/invoices/${ev.entity_id}`)
          }}
        />
      )}
    </>
  )
}
