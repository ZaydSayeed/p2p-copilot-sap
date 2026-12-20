// Thin API client. Signed in through Cognito, requests carry the ID token; in local demo
// mode the chosen role is sent as headers instead. The server enforces every permission.
import { idToken } from './auth'

export type Role = 'ap_clerk' | 'ap_supervisor' | 'procurement_manager' | 'auditor'

export const ROLES: { role: Role; user: string; label: string }[] = [
  { role: 'ap_clerk', user: 'alex.clerk', label: 'AP clerk' },
  { role: 'ap_supervisor', user: 'sam.supervisor', label: 'AP supervisor' },
  { role: 'procurement_manager', user: 'pat.buyer', label: 'Procurement manager' },
  { role: 'auditor', user: 'ira.auditor', label: 'Internal auditor' },
]

export function currentRole() {
  const saved = localStorage.getItem('role') as Role | null
  return ROLES.find((r) => r.role === saved) ?? ROLES[0]
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const who = currentRole()
  const token = idToken()
  const identity: Record<string, string> = token
    ? { Authorization: `Bearer ${token}` }
    : { 'X-User': who.user, 'X-Role': who.role }
  const res = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...identity, ...(init.headers ?? {}) },
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch { /* keep statusText */ }
    throw new ApiError(res.status, detail)
  }
  return res.json() as Promise<T>
}

export const post = <T,>(path: string, body?: unknown) =>
  api<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })

// ---- response types (mirror backend/app/api)

export interface InvoiceSummary {
  supplier_invoice: string
  fiscal_year: string
  supplier: string
  supplier_name: string
  supplier_reference: string
  document_date: string
  gross_amount: string
  currency: string
  status: string
  payment_block: 'R' | 'A' | null
  exception_codes: string[]
  amount_at_risk: string
  max_severity: Severity | null
}

export type Severity = 'critical' | 'high' | 'medium' | 'low'

export interface MatchLine {
  supplier_invoice_item: string
  purchase_order: string
  purchase_order_item: string
  material: string | null
  description: string | null
  invoice: { quantity: string; unit: string; unit_price: string | null; amount: string }
  purchase_order_line: null | {
    quantity: string
    unit: string
    unit_price: string
    contract: string | null
    contract_price: string | null
  }
  goods_receipt: { quantity_received: string }
}

export interface InvoiceException {
  id: number
  code: string
  tolerance_key: string | null
  severity: Severity
  amount_at_risk: string
  status: string
  supplier_invoice_item: string | null
  message: string | null
}

export interface AuditEvent {
  id?: number
  occurred_at: string
  actor: string
  action: string
  entity_id?: string
  payload: Record<string, unknown>
  note: string | null
}

export interface InvoiceDetail {
  supplier_invoice: string
  fiscal_year: string
  status: string
  payment_block: 'R' | 'A' | null
  supplier: {
    supplier: string
    name: string
    country: string
    payment_terms: string | null
    tax_number_master: string | null
    bank_account_master: string | null
  }
  header: {
    supplier_reference: string
    document_date: string
    currency: string
    gross_amount: string
    tax_amount: string
    net_of_lines: string
    tax_number_on_invoice: string | null
    bank_account_on_invoice: string | null
  }
  purchase_orders: { purchase_order: string; purchase_order_date: string }[]
  lines: MatchLine[]
  exceptions: InvoiceException[]
  audit: AuditEvent[]
}

export interface Recommendation {
  summary: string
  recommended_action: string
  rationale: string
  next_steps: string[]
  citations: string[]
  release_authority: string
  ai_generated: boolean
  validation_errors: string[]
}

export interface Kpis {
  invoices: number
  by_status: Record<string, number>
  touchless_rate: number | null
  open_exceptions: number
  open_amount_at_risk: string
  fraud_risk_amount_stopped: string
  by_code: { code: string; count: number; amount_at_risk: string }[]
  by_severity: { severity: Severity; count: number; amount_at_risk: string }[]
  ai: { calls: number; avg_latency_ms: number; tokens: number; valid_output_rate: number | null }
}

export interface Scorecard {
  supplier: string
  supplier_name: string
  country: string
  invoices: number
  spend: string
  clean_invoice_rate: number
  exceptions: number
  amount_at_risk: string
  fraud_flags: number
  pricing_issues: number
}
