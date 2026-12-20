import {
  AnalyticalTable,
  ObjectStatus,
  Option,
  Select,
  Tag,
  Toolbar,
  ToolbarSpacer,
} from '@ui5/webcomponents-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type InvoiceSummary } from '../api'
import { date, label, severityState, statusState, usd } from '../format'
import { LoadError, Loading } from './common'

const STATUSES = [
  { key: 'blocked', text: 'Blocked' },
  { key: 'released', text: 'Released' },
  { key: 'rejected', text: 'Rejected' },
  { key: 'posted', text: 'Posted' },
  { key: '', text: 'All invoices' },
]
const SEVERITIES = ['', 'critical', 'high', 'medium', 'low']
const rank = { critical: 4, high: 3, medium: 2, low: 1 } as const

export default function Queue() {
  const navigate = useNavigate()
  const [status, setStatus] = useState('blocked')
  const [severity, setSeverity] = useState('')
  const params = new URLSearchParams({ limit: '500', ...(status && { status }), ...(severity && { severity }) })
  const { data, error, isLoading } = useQuery({
    queryKey: ['invoices', status, severity],
    queryFn: () => api<{ total: number; items: InvoiceSummary[] }>(`/api/invoices?${params}`),
  })

  const rows = (data?.items ?? []).slice().sort(
    (a, b) =>
      (rank[b.max_severity ?? 'low'] ?? 0) - (rank[a.max_severity ?? 'low'] ?? 0) ||
      a.document_date.localeCompare(b.document_date),
  )

  const columns = [
    {
      Header: 'Severity', accessor: 'max_severity', width: 95,
      Cell: ({ value }: { value: InvoiceSummary['max_severity'] }) =>
        value ? <ObjectStatus state={severityState(value) as never}>{value}</ObjectStatus> : null,
    },
    { Header: 'Invoice', accessor: 'supplier_invoice', width: 115 },
    { Header: 'Supplier', accessor: 'supplier_name', minWidth: 210 },
    { Header: 'Supplier ref.', accessor: 'supplier_reference', width: 120 },
    { Header: 'Date', accessor: 'document_date', width: 120, Cell: ({ value }: { value: string }) => date(value) },
    {
      Header: 'Exceptions', accessor: 'exception_codes', minWidth: 220,
      Cell: ({ value }: { value: string[] }) => (
        <span style={{ display: 'flex', gap: '0.25rem', flexWrap: 'wrap' }}>
          {value.map((c) => <Tag key={c} design="Neutral" hideStateIcon>{label(c)}</Tag>)}
        </span>
      ),
    },
    { Header: 'Gross', accessor: 'gross_amount', hAlign: 'End', width: 130, Cell: ({ value }: { value: string }) => <span className="num">{usd(value)}</span> },
    { Header: 'At risk', accessor: 'amount_at_risk', hAlign: 'End', width: 130, Cell: ({ value }: { value: string }) => <span className="num">{Number(value) ? usd(value) : ''}</span> },
    {
      Header: 'Status', accessor: 'status', width: 120,
      Cell: ({ row }: { row: { original: InvoiceSummary } }) => (
        <ObjectStatus state={statusState(row.original.status) as never}>
          {row.original.status}{row.original.payment_block ? ` (${row.original.payment_block})` : ''}
        </ObjectStatus>
      ),
    },
  ]

  return (
    <>
      <h1 className="page-title">Exceptions queue</h1>
      <Toolbar>
        <Select
          accessibleName="Status"
          onChange={(e) => setStatus((e.detail.selectedOption as HTMLElement).dataset.key ?? '')}
        >
          {STATUSES.map((s) => (
            <Option key={s.key} data-key={s.key} selected={s.key === status}>{s.text}</Option>
          ))}
        </Select>
        <Select
          accessibleName="Severity"
          onChange={(e) => setSeverity((e.detail.selectedOption as HTMLElement).dataset.key ?? '')}
        >
          {SEVERITIES.map((s) => (
            <Option key={s} data-key={s} selected={s === severity}>{s ? `Severity: ${s}` : 'Any severity'}</Option>
          ))}
        </Select>
        <ToolbarSpacer />
        <span className="muted">{data ? `${data.total} invoices, most severe first` : ''}</span>
      </Toolbar>
      {isLoading ? <Loading /> : error ? <LoadError error={error} /> : (
        <AnalyticalTable
          data={rows}
          columns={columns as never}
          visibleRows={18}
          onRowClick={(e) => {
            const inv = (e.detail.row as unknown as { original: InvoiceSummary }).original
            navigate(`/invoices/${inv.supplier_invoice}/${inv.fiscal_year}`)
          }}
          noDataText="Nothing is blocked. Every invoice in this view matched within tolerance."
        />
      )}
    </>
  )
}
