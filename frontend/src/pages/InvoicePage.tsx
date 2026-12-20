import {
  Bar,
  Button,
  Dialog,
  Label,
  MessageStrip,
  ObjectPage,
  ObjectPageHeader,
  ObjectPageSection,
  ObjectPageTitle,
  ObjectStatus,
  Tag,
  Text,
  TextArea,
  Title,
} from '@ui5/webcomponents-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, post, type InvoiceDetail, type InvoiceException, type MatchLine, type Recommendation } from '../api'
import {
  ACTION_LABEL,
  BLOCK_LABEL,
  date,
  dateTime,
  label,
  qty,
  statusState,
  usd,
} from '../format'
import { LoadError, Loading } from './common'

const LINE_CODES = new Set(['PRICE_VARIANCE', 'QUANTITY_VARIANCE', 'NO_GOODS_RECEIPT', 'UNIT_OF_MEASURE_MISMATCH', 'UNMATCHED_PO_LINE', 'OFF_CONTRACT_PRICE'])
const stripDesign = (s: InvoiceException['severity']) =>
  s === 'critical' || s === 'high' ? 'Negative' : s === 'medium' ? 'Critical' : 'Information'

function MatchGrid({ detail }: { detail: InvoiceDetail }) {
  const byLine = new Map<string, Set<string>>()
  for (const e of detail.exceptions) {
    if (e.supplier_invoice_item && e.status === 'open') {
      if (!byLine.has(e.supplier_invoice_item)) byLine.set(e.supplier_invoice_item, new Set())
      byLine.get(e.supplier_invoice_item)!.add(e.code)
    }
  }
  const varianceFor = (l: MatchLine) => {
    if (!l.purchase_order_line || l.invoice.unit_price === null) return null
    return (Number(l.invoice.unit_price) - Number(l.purchase_order_line.unit_price)) * Number(l.invoice.quantity)
  }
  const flag = (l: MatchLine, code: string) => byLine.get(l.supplier_invoice_item)?.has(code)

  return (
    <div style={{ overflowX: 'auto' }}>
      <table className="match" aria-label="Three-way match: purchase order, goods receipt and invoice per line">
        <thead>
          <tr>
            <th rowSpan={2}>PO line</th>
            <th className="group sep" colSpan={3}>Ordered (PO)</th>
            <th className="group sep" colSpan={1}>Received (GR)</th>
            <th className="group sep" colSpan={3}>Invoiced</th>
            <th className="group sep" rowSpan={2}>Price variance</th>
          </tr>
          <tr>
            <th className="sep">Qty</th><th>Unit price</th><th>Contract price</th>
            <th className="sep">Qty</th>
            <th className="sep">Qty</th><th>Unit price</th><th>Amount</th>
          </tr>
        </thead>
        <tbody>
          {detail.lines.map((l) => {
            const po = l.purchase_order_line
            const v = varianceFor(l)
            const unitBad = flag(l, 'UNIT_OF_MEASURE_MISMATCH')
            const qtyBad = flag(l, 'QUANTITY_VARIANCE') || flag(l, 'NO_GOODS_RECEIPT')
            const priceBad = flag(l, 'PRICE_VARIANCE')
            const contractBad = flag(l, 'OFF_CONTRACT_PRICE')
            return (
              <tr key={l.supplier_invoice_item}>
                <td>
                  <div>{l.purchase_order} / {Number(l.purchase_order_item)}</div>
                  <div className="muted">{l.description ?? 'Not on the purchase order'}</div>
                </td>
                {po ? (
                  <>
                    <td className="sep">{qty(po.quantity)} {po.unit}</td>
                    <td className={contractBad ? 'warn' : ''}>{usd(po.unit_price)}</td>
                    <td className={contractBad ? 'warn' : 'muted'}>{po.contract_price ? usd(po.contract_price) : 'No contract'}</td>
                  </>
                ) : (
                  <td className="sep bad" colSpan={3}>No such PO item</td>
                )}
                <td className={`sep ${qtyBad ? 'bad' : ''}`}>{qty(l.goods_receipt.quantity_received)}{po ? ` ${po.unit}` : ''}</td>
                <td className={`sep ${qtyBad || unitBad ? 'bad' : ''}`}>{qty(l.invoice.quantity)} {l.invoice.unit}</td>
                <td className={priceBad ? 'bad' : ''}>{l.invoice.unit_price ? usd(l.invoice.unit_price) : ''}</td>
                <td>{usd(l.invoice.amount)}</td>
                <td className={`sep ${priceBad ? 'bad' : v !== null && Math.abs(v) < 0.005 ? 'ok' : ''}`}>
                  {v === null ? '' : Math.abs(v) < 0.005 ? 'Matches' : (
                    <>
                      {`${v > 0 ? '+' : ''}${usd(v)}`}
                      {!priceBad && <div className="muted" style={{ fontSize: 'var(--sapFontSmallSize)' }}>{v < 0 ? 'Billed below PO' : 'Within tolerance'}</div>}
                    </>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
        <tfoot>
          <tr>
            <td colSpan={7}>
              Lines {usd(detail.header.net_of_lines)} + tax {usd(detail.header.tax_amount)} ={' '}
              {usd(Number(detail.header.net_of_lines) + Number(detail.header.tax_amount))}; invoice total
            </td>
            <td>{usd(detail.header.gross_amount)}</td>
            {(() => {
              const diff = Number(detail.header.gross_amount) - Number(detail.header.net_of_lines) - Number(detail.header.tax_amount)
              const bad = detail.exceptions.some((e) => e.code === 'HEADER_TOTAL_MISMATCH' && e.status === 'open')
              return (
                <td className={`sep ${bad ? 'bad' : Math.abs(diff) < 0.005 ? 'ok' : ''}`}>
                  {Math.abs(diff) < 0.005 ? 'Adds up' : `${diff > 0 ? '+' : ''}${usd(diff)}`}
                </td>
              )
            })()}
          </tr>
        </tfoot>
      </table>
    </div>
  )
}

function MasterDataCheck({ detail }: { detail: InvoiceDetail }) {
  const rows = [
    ['Tax ID', detail.supplier.tax_number_master, detail.header.tax_number_on_invoice],
    ['Bank account', detail.supplier.bank_account_master, detail.header.bank_account_on_invoice],
  ] as const
  return (
    <table className="match" aria-label="Invoice compared with supplier master data" style={{ maxWidth: '44rem' }}>
      <thead><tr><th /><th>Supplier master record</th><th>Printed on the invoice</th></tr></thead>
      <tbody>
        {rows.map(([name, master, printed]) => {
          const differs = master && printed !== master
          const missing = master && !printed
          return (
            <tr key={name}>
              <td>{name}</td>
              <td>{master ?? 'Not held'}</td>
              <td className={missing || differs ? 'bad' : 'ok'}>{printed ?? 'Missing'}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function RecommendationPanel({ invoice, year, blocked }: { invoice: string; year: string; blocked: boolean }) {
  const queryClient = useQueryClient()
  const explain = useMutation({
    mutationFn: () => post<Recommendation>(`/api/invoices/${invoice}/${year}/explain`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['invoice', invoice, year] }),
  })
  const r = explain.data
  return (
    <div style={{ maxWidth: '44rem' }}>
      {!r && (
        <>
          <Text>The copilot explains the exceptions in plain English and recommends an action from the ones the policy allows. You make the decision.</Text>
          <div style={{ marginTop: '0.75rem' }}>
            <Button design="Emphasized" icon="ai" disabled={!blocked || explain.isPending} onClick={() => explain.mutate()}>
              {explain.isPending ? 'Asking IBM Granite...' : 'Explain and recommend'}
            </Button>
          </div>
        </>
      )}
      {explain.error && <MessageStrip design="Negative" hideCloseButton>{(explain.error as Error).message}</MessageStrip>}
      {r && (
        <div style={{ display: 'grid', gap: '0.75rem' }}>
          <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
            <Title level="H4">{ACTION_LABEL[r.recommended_action] ?? r.recommended_action}</Title>
            {r.ai_generated
              ? <Tag design="Information" hideStateIcon>Written by IBM Granite, checked against the facts</Tag>
              : <Tag design="Critical" hideStateIcon>Rule-based: the AI draft failed a check</Tag>}
          </div>
          <Text>{r.summary}</Text>
          <Text>{r.rationale}</Text>
          <div>
            <Label>Next steps</Label>
            <ol style={{ margin: '0.25rem 0 0', paddingLeft: '1.25rem', lineHeight: 1.6 }}>
              {r.next_steps.map((s) => <li key={s}>{s}</li>)}
            </ol>
          </div>
          <div><Label>Who may release:</Label> <Text>{r.release_authority}</Text></div>
          <div><Label>Policy cited:</Label> <Text>{r.citations.map((c) => `section ${c}`).join(', ')}</Text></div>
          {!r.ai_generated && r.validation_errors.length > 0 && (
            <MessageStrip design="Information" hideCloseButton>
              Why the AI draft was not shown: {r.validation_errors.join('; ')}.
            </MessageStrip>
          )}
        </div>
      )}
    </div>
  )
}

type DecisionKind = 'release' | 'reject'

export default function InvoicePage() {
  const { invoice = '', year = '' } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [decision, setDecision] = useState<DecisionKind | null>(null)
  const [note, setNote] = useState('')
  const { data, error, isLoading } = useQuery({
    queryKey: ['invoice', invoice, year],
    queryFn: () => api<InvoiceDetail>(`/api/invoices/${invoice}/${year}`),
  })
  const decide = useMutation({
    mutationFn: (kind: DecisionKind) => post(`/api/invoices/${invoice}/${year}/${kind}`, { note }),
    onSuccess: () => {
      setDecision(null)
      setNote('')
      queryClient.invalidateQueries()
    },
  })

  if (isLoading) return <Loading />
  if (error || !data) return <LoadError error={error} />
  const open = data.exceptions.filter((e) => e.status === 'open')
  const headerExceptions = open.filter((e) => !LINE_CODES.has(e.code))
  const blocked = data.status === 'blocked'

  return (
    <>
      <ObjectPage
        style={{ height: 'calc(100vh - 7rem)' }}
        titleArea={
          <ObjectPageTitle
            header={`Invoice ${data.supplier_invoice}`}
            subHeader={`${data.supplier.name}, supplier reference ${data.header.supplier_reference}`}
            actionsBar={<Button design="Transparent" icon="nav-back" onClick={() => navigate('/queue')}>Back to queue</Button>}
          >
            <ObjectStatus state={statusState(data.status) as never} inverted>{data.status}</ObjectStatus>
          </ObjectPageTitle>
        }
        headerArea={
          <ObjectPageHeader>
            <div style={{ display: 'flex', gap: '3rem', flexWrap: 'wrap' }}>
              <div><Label>Invoice date</Label><div>{date(data.header.document_date)}</div></div>
              <div><Label>Total</Label><div className="num" style={{ textAlign: 'left' }}>{usd(data.header.gross_amount)}</div></div>
              <div><Label>Purchase order</Label><div>{data.purchase_orders.map((p) => `${p.purchase_order} (${date(p.purchase_order_date)})`).join(', ') || 'None found'}</div></div>
              <div><Label>Payment terms</Label><div>{data.supplier.payment_terms ?? 'Not set'}</div></div>
              <div><Label>Payment block</Label><div>{data.payment_block ? BLOCK_LABEL[data.payment_block] : 'None'}</div></div>
            </div>
          </ObjectPageHeader>
        }
        footerArea={blocked ? (
          <Bar
            design="FloatingFooter"
            endContent={
              <>
                <Button design="Positive" onClick={() => setDecision('release')}>Release block</Button>
                <Button design="Negative" onClick={() => setDecision('reject')}>Reject invoice</Button>
              </>
            }
          />
        ) : undefined}
      >
        <ObjectPageSection id="exceptions" titleText={`What's wrong (${open.length})`}>
          {open.length === 0 ? <Text>No open exceptions. This invoice matched or was decided.</Text> : (
            <div style={{ display: 'grid', gap: '0.5rem', maxWidth: '60rem' }}>
              {open.map((e) => (
                <MessageStrip key={e.id} design={stripDesign(e.severity)} hideCloseButton>
                  <b>{label(e.code)}</b>
                  {e.tolerance_key ? ` (SAP tolerance key ${e.tolerance_key})` : ''}
                  {Number(e.amount_at_risk) ? `, ${usd(e.amount_at_risk)} at risk` : ''}. {e.message}
                </MessageStrip>
              ))}
            </div>
          )}
        </ObjectPageSection>
        <ObjectPageSection id="match" titleText="Three-way match">
          <MatchGrid detail={data} />
        </ObjectPageSection>
        <ObjectPageSection id="master" titleText="Supplier master data check">
          <MasterDataCheck detail={data} />
          {headerExceptions.length === 0 && <Text className="muted">Tax ID and bank account agree with the master record.</Text>}
        </ObjectPageSection>
        <ObjectPageSection id="copilot" titleText="Copilot recommendation">
          <RecommendationPanel invoice={invoice} year={year} blocked={blocked} />
        </ObjectPageSection>
        <ObjectPageSection id="history" titleText="History">
          <table className="data-table" aria-label="Audit trail for this invoice">
            <thead><tr><th>When</th><th>Who</th><th>What</th><th>Reason</th></tr></thead>
            <tbody>
              {data.audit.slice().reverse().map((a, i) => (
                <tr key={i}>
                  <td>{dateTime(a.occurred_at)}</td>
                  <td>{a.actor}</td>
                  <td>{a.action}</td>
                  <td>{a.note ?? (a.payload.codes ? (a.payload.codes as string[]).map(label).join(', ') : '')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ObjectPageSection>
      </ObjectPage>

      <Dialog
        open={decision !== null}
        headerText={decision === 'release' ? 'Release the payment block' : 'Reject the invoice'}
        onClose={() => { setDecision(null); decide.reset() }}
        footer={
          <Bar
            endContent={
              <>
                <Button
                  design="Emphasized"
                  disabled={note.trim().length < 5 || decide.isPending}
                  onClick={() => decision && decide.mutate(decision)}
                >
                  {decision === 'release' ? 'Release block' : 'Reject invoice'}
                </Button>
                <Button design="Transparent" onClick={() => { setDecision(null); decide.reset() }}>Cancel</Button>
              </>
            }
          />
        }
      >
        <div style={{ display: 'grid', gap: '0.5rem', width: 'min(32rem, 80vw)' }}>
          <Label for="decision-note" required>Reason (recorded in the audit log, policy 5.1)</Label>
          <TextArea id="decision-note" rows={4} value={note} onInput={(e) => setNote((e.target as unknown as { value: string }).value)} />
          {decide.error && <MessageStrip design="Negative" hideCloseButton>{(decide.error as Error).message}</MessageStrip>}
        </div>
      </Dialog>
    </>
  )
}
