import type { Severity } from './api'

const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
export const usd = (v: string | number | null | undefined) =>
  v === null || v === undefined ? '' : money.format(Number(v))
const money0 = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
export const usd0 = (v: string | number) => money0.format(Number(v))
export const qty = (v: string | number) => Number(v).toLocaleString('en-US', { maximumFractionDigits: 3 })
export const pct = (v: number | null | undefined) =>
  v === null || v === undefined ? '–' : `${(v * 100).toFixed(1)}%`
export const date = (v: string) =>
  new Date(v.length === 10 ? `${v}T00:00:00` : v).toLocaleDateString('en-US', {
    year: 'numeric', month: 'short', day: 'numeric',
  })
export const dateTime = (v: string) =>
  new Date(v).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' })

// Plain-language names for the matching engine's exception codes.
export const EXCEPTION_LABEL: Record<string, string> = {
  PRICE_VARIANCE: 'Price variance',
  QUANTITY_VARIANCE: 'Quantity variance',
  NO_GOODS_RECEIPT: 'No goods receipt',
  HEADER_TOTAL_MISMATCH: 'Total does not add up',
  UNIT_OF_MEASURE_MISMATCH: 'Unit of measure mismatch',
  UNMATCHED_PO_LINE: 'Line not on the PO',
  OFF_CONTRACT_PRICE: 'PO above contract price',
  DUPLICATE_INVOICE: 'Duplicate invoice',
  INVOICE_BEFORE_PO: 'Invoice dated before PO',
  BANK_DETAILS_CHANGED: 'Bank details changed',
  MISSING_TAX_ID: 'Missing tax ID',
}
export const label = (code: string) => EXCEPTION_LABEL[code] ?? code

export const ACTION_LABEL: Record<string, string> = {
  request_credit_memo: 'Request a credit memo',
  ask_buyer_to_correct_po_price: 'Ask the buyer to correct the PO price',
  wait_for_goods_receipt: 'Wait for the goods receipt',
  ask_receiving_to_post_goods_receipt: 'Ask receiving to post the goods receipt',
  request_corrected_invoice: 'Request a corrected invoice',
  ask_buyer_to_confirm_unit_conversion: 'Ask the buyer to confirm the unit conversion',
  ask_supplier_which_po_line: 'Ask the supplier which PO line this is',
  escalate_to_procurement_manager: 'Escalate to the procurement manager',
  reject_as_duplicate: 'Reject as a duplicate',
  verify_bank_details_by_callback: 'Verify bank details by call-back',
}

// ObjectStatus / Tag states from the SAP semantic palette.
export const severityState = (s: Severity | null) =>
  s === 'critical' || s === 'high' ? 'Negative' : s === 'medium' ? 'Critical' : s === 'low' ? 'Information' : 'None'

export const statusState = (s: string) =>
  ({ blocked: 'Negative', posted: 'Positive', released: 'Positive', rejected: 'Critical' } as Record<string, string>)[s] ?? 'None'

export const BLOCK_LABEL: Record<string, string> = {
  R: 'Block R (invoice verification)',
  A: 'Block A (blocked for payment)',
}
