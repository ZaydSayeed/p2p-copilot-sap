import { AnalyticalTable, ObjectStatus } from '@ui5/webcomponents-react'
import { useQuery } from '@tanstack/react-query'
import { api, type Scorecard } from '../api'
import { pct, usd } from '../format'
import { LoadError, Loading } from './common'

const rate = (v: number) => (
  <ObjectStatus state={(v >= 0.75 ? 'Positive' : v >= 0.5 ? 'Critical' : 'Negative') as never}>{pct(v)}</ObjectStatus>
)

export default function Suppliers() {
  const { data, error, isLoading } = useQuery({
    queryKey: ['scorecards'],
    queryFn: () => api<Scorecard[]>('/api/suppliers/scorecards'),
  })
  const num = (v: number | string, f: (x: string) => string = String) => <span className="num">{f(String(v))}</span>
  const columns = [
    { Header: 'Supplier', accessor: 'supplier_name', minWidth: 230 },
    { Header: 'Country', accessor: 'country', width: 90 },
    { Header: 'Invoices', accessor: 'invoices', hAlign: 'End', width: 100, Cell: ({ value }: { value: number }) => num(value) },
    { Header: 'Spend', accessor: 'spend', hAlign: 'End', width: 140, Cell: ({ value }: { value: string }) => num(value, usd) },
    { Header: 'Clean invoices', accessor: 'clean_invoice_rate', width: 130, Cell: ({ value }: { value: number }) => rate(value) },
    { Header: 'Exceptions', accessor: 'exceptions', hAlign: 'End', width: 110, Cell: ({ value }: { value: number }) => num(value) },
    { Header: 'Pricing issues', accessor: 'pricing_issues', hAlign: 'End', width: 120, Cell: ({ value }: { value: number }) => num(value) },
    {
      Header: 'Fraud flags', accessor: 'fraud_flags', hAlign: 'End', width: 110,
      Cell: ({ value }: { value: number }) => value ? <ObjectStatus state={'Negative' as never}>{value}</ObjectStatus> : num(0),
    },
    { Header: 'At risk', accessor: 'amount_at_risk', hAlign: 'End', width: 130, Cell: ({ value }: { value: string }) => num(value, usd) },
  ]
  return (
    <>
      <h1 className="page-title">Supplier scorecards</h1>
      <p className="muted" style={{ maxWidth: '44rem' }}>
        Share of each supplier's invoices that matched with no exception, worst first. Pricing issues
        are price variances and PO prices above contract; fraud flags are duplicates and bank-detail changes.
      </p>
      {isLoading ? <Loading /> : error ? <LoadError error={error} /> : (
        <AnalyticalTable data={data ?? []} columns={columns as never} visibleRows={20} />
      )}
    </>
  )
}
