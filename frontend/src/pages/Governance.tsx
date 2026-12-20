import { AnalyticalTable, Card, CardHeader, ObjectStatus } from '@ui5/webcomponents-react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api'
import { dateTime, pct } from '../format'
import { LoadError, Loading } from './common'

interface PurposeRow {
  purpose: string
  model: string
  prompt_version: string
  calls: number
  valid_rate: number
  avg_latency_ms: number
  p95_latency_ms: number
  prompt_tokens: number
  completion_tokens: number
  last_call: string
}
interface CallRow {
  id: number
  occurred_at: string
  purpose: string
  model: string
  prompt_version: string
  entity_id: string | null
  valid: boolean
  latency_ms: number
  tokens: number
  summary: string
}

const PURPOSE: Record<string, string> = {
  exception_explainer: 'Exception explanations',
  policy_qa: 'Policy questions',
  nl_analytics: 'Data questions',
}
const seconds = (ms: number) => `${(ms / 1000).toFixed(1)}s`

export default function Governance() {
  const { data, error, isLoading } = useQuery({
    queryKey: ['governance'],
    queryFn: () => api<{ by_purpose: PurposeRow[]; recent: CallRow[] }>('/api/governance/ai?limit=200'),
  })
  if (isLoading) return <Loading />
  if (error || !data) return <LoadError error={error} />

  const recentColumns = [
    { Header: 'When', accessor: 'occurred_at', width: 180, Cell: ({ value }: { value: string }) => dateTime(value) },
    { Header: 'Use', accessor: 'purpose', width: 190, Cell: ({ value }: { value: string }) => PURPOSE[value] ?? value },
    {
      Header: 'Checks', accessor: 'valid', width: 110,
      Cell: ({ value }: { value: boolean }) => (
        <ObjectStatus state={(value ? 'Positive' : 'Critical') as never}>{value ? 'Passed' : 'Failed'}</ObjectStatus>
      ),
    },
    { Header: 'Latency', accessor: 'latency_ms', hAlign: 'End', width: 100, Cell: ({ value }: { value: number }) => <span className="num">{seconds(value)}</span> },
    { Header: 'Tokens', accessor: 'tokens', hAlign: 'End', width: 100, Cell: ({ value }: { value: number }) => <span className="num">{value.toLocaleString()}</span> },
    { Header: 'What happened', accessor: 'summary' },
  ]

  return (
    <>
      <h1 className="page-title">AI governance</h1>
      <p className="muted" style={{ maxWidth: '44rem' }}>
        Every model call, with the model and prompt version that produced it and whether its output
        passed the checks. A failed check means the output was not shown: the explainer falls back to a
        rule-based explanation, the copilot declines.
      </p>
      <div className="kpis">
        {data.by_purpose.map((p) => (
          <Card key={`${p.purpose}-${p.prompt_version}`} header={<CardHeader titleText={PURPOSE[p.purpose] ?? p.purpose} subtitleText={`${p.model}, prompt ${p.prompt_version}`} />}>
            <div className="card-body" style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '0.75rem' }}>
              <div><div className="kpi-value">{p.calls}</div><div className="kpi-label">Calls</div></div>
              <div><div className="kpi-value">{pct(p.valid_rate)}</div><div className="kpi-label">Passed checks</div></div>
              <div><div className="kpi-value">{seconds(p.p95_latency_ms)}</div><div className="kpi-label">95th percentile latency</div></div>
              <div><div className="kpi-value">{(p.prompt_tokens + p.completion_tokens).toLocaleString()}</div><div className="kpi-label">Tokens</div></div>
            </div>
          </Card>
        ))}
      </div>
      <AnalyticalTable data={data.recent} columns={recentColumns as never} visibleRows={15} noDataText="No model calls yet." />
    </>
  )
}
