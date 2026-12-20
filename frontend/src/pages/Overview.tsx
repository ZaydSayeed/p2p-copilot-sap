import { Card, CardHeader } from '@ui5/webcomponents-react'
import { BarChart, DonutChart } from '@ui5/webcomponents-react-charts'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { api, type Kpis } from '../api'
import { label, pct, usd0 } from '../format'
import { LoadError, Loading } from './common'

export default function Overview() {
  const navigate = useNavigate()
  const { data, error, isLoading } = useQuery({ queryKey: ['kpis'], queryFn: () => api<Kpis>('/api/kpis') })
  if (isLoading) return <Loading />
  if (error || !data) return <LoadError error={error} />

  const blocked = data.by_status.blocked ?? 0
  const tiles = [
    { value: data.invoices.toLocaleString(), label: 'Invoices processed' },
    { value: pct(data.touchless_rate), label: 'Posted with no human touch' },
    { value: blocked.toLocaleString(), label: 'Blocked, waiting in the queue', link: '/queue' },
    { value: usd0(data.open_amount_at_risk), label: 'Amount at risk in open exceptions', link: '/queue' },
    { value: usd0(data.fraud_risk_amount_stopped), label: 'Duplicate and bank-change payments stopped' },
  ]
  const byCode = data.by_code.map((c) => ({ ...c, name: label(c.code), amount: Number(c.amount_at_risk) }))
  const bySeverity = ['critical', 'high', 'medium', 'low'].map((s) => {
    const row = data.by_severity.find((r) => r.severity === s)
    return { severity: s[0].toUpperCase() + s.slice(1), count: row?.count ?? 0 }
  })

  return (
    <>
      <h1 className="page-title">Overview</h1>
      <div className="kpis">
        {tiles.map((t) => (
          <Card key={t.label} onClick={t.link ? () => navigate(t.link!) : undefined} style={{ cursor: t.link ? 'pointer' : 'default' }}>
            <div className="kpi">
              <div className="kpi-value">{t.value}</div>
              <div className="kpi-label">{t.label}</div>
            </div>
          </Card>
        ))}
      </div>
      <div className="overview-grid">
        <Card header={<CardHeader titleText="Amount at risk by exception" subtitleText="Open exceptions, largest first" />}>
          <div className="card-body">
            <BarChart
              dataset={byCode}
              dimensions={[{ accessor: 'name' }]}
              measures={[{ accessor: 'amount', label: 'Amount at risk', formatter: (v: number) => usd0(v) }]}
              style={{ height: '22rem' }}
              onClick={() => navigate('/queue')}
            />
          </div>
        </Card>
        <Card header={<CardHeader titleText="Open exceptions by severity" subtitleText="Critical means fraud risk: duplicates and bank-detail changes" />}>
          <div className="card-body">
            <DonutChart
              dataset={bySeverity}
              dimension={{ accessor: 'severity' }}
              measure={{
                accessor: 'count',
                colors: ['var(--sapNegativeColor)', 'var(--sapCriticalColor)', 'var(--sapInformativeColor)', 'var(--sapNeutralColor)'],
              }}
              style={{ height: '22rem' }}
            />
          </div>
        </Card>
        <Card className="span-all" header={<CardHeader titleText="AI usage" subtitleText="Every model call is logged with model, prompt version and tokens" />}>
          <div className="card-body kpis" style={{ marginBottom: 0 }}>
            <div><div className="kpi-value">{data.ai.calls}</div><div className="kpi-label">Model calls</div></div>
            <div><div className="kpi-value">{(data.ai.avg_latency_ms / 1000).toFixed(1)}s</div><div className="kpi-label">Average latency</div></div>
            <div><div className="kpi-value">{data.ai.tokens.toLocaleString()}</div><div className="kpi-label">Tokens used</div></div>
            <div><div className="kpi-value">{pct(data.ai.valid_output_rate)}</div><div className="kpi-label">Outputs passing validation</div></div>
          </div>
        </Card>
      </div>
    </>
  )
}
