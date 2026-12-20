# Ridgeline Components Co. — Accounts Payable and Procurement Policy

Policy owner: Corporate Controller. Applies to company code 1000 (Ridgeline Components Co., US).
Version 3.1. This is a fictional policy written for the P2P Copilot portfolio project.

## 1. Purpose and scope

### 1.1 Purpose
This policy sets the rules for buying goods and services and for paying supplier invoices. Its goals are to pay only for what was ordered and received, at the agreed price, to the right supplier, exactly once.

### 1.2 Scope
The policy applies to all purchases of direct materials, indirect materials and services by company code 1000, and to every supplier invoice posted in SAP S/4HANA. Employee expenses and payroll are out of scope and are covered by separate policies.

### 1.3 Roles
AP clerks verify and post invoices and work the exceptions queue. Procurement managers (buyers) own purchase orders, supplier relationships and contract prices. The AP supervisor approves releases above a clerk's authority. Internal audit reviews the audit trail and may not change transactions.

## 2. Purchasing

### 2.1 Purchase order required
Every purchase must have an approved purchase order (PO) in SAP before the supplier is engaged. The only exceptions are utilities, taxes and items listed in the no-PO list maintained by the Controller. An invoice dated before its PO date indicates the goods were ordered outside procurement ("after-the-fact PO") and must be reported to the procurement manager.

### 2.2 Contract prices
Where a purchase contract (outline agreement) exists for a material and supplier, the PO must reference the contract and use the contract price. A PO price more than 2% above the contract price is not permitted without written approval from the procurement manager, documented on the PO.

### 2.3 Approval limits for purchase orders
POs up to $5,000 are approved by the requesting department head. POs from $5,000 to $50,000 also need the procurement manager. POs above $50,000 also need the CFO.

## 3. Invoice verification (three-way match)

### 3.1 Three-way match
Every PO invoice is matched in SAP invoice verification (MIRO) against the purchase order (price and items) and the goods receipt (quantity received, MIGO movement type 101). An invoice that matches within the tolerances in this section posts automatically and is released for payment. An invoice outside tolerance posts with payment block R and enters the exceptions queue.

### 3.2 Price tolerance (tolerance key PP)
An invoice line may exceed the PO unit price by at most 2% and at most $50.00 per line, whichever is stricter. Billing below the PO price is accepted. A price variance beyond tolerance is resolved by asking the supplier for a credit memo, or by the buyer correcting the PO if the higher price was genuinely agreed.

### 3.3 Quantity tolerance (tolerance keys DQ and DW)
The quantity invoiced may not exceed the quantity received and not yet invoiced. There is no quantity tolerance: any excess blocks the invoice (DQ). If no goods receipt exists at all, the invoice is blocked (DW) until the receiving department posts the goods receipt or confirms the goods were never received.

### 3.4 Small differences (tolerance key BD)
If the invoice total differs from the sum of its lines plus tax by $10.00 or less, the difference is accepted and posted to the small-differences account. A larger difference blocks the invoice and the supplier must send a corrected invoice.

### 3.5 Units of measure
The invoice must be in the PO's unit of measure. An invoice in a different unit (for example boxes instead of each) cannot be compared and is blocked until the supplier reissues it in the PO unit or the buyer confirms the conversion.

### 3.6 Lines without a PO reference
An invoice line that refers to a PO item that does not exist is blocked. It is never paid by matching it to another line. The AP clerk asks the supplier which order the line belongs to.

## 4. Duplicate payments and fraud prevention

### 4.1 Duplicate invoices
An invoice from the same supplier with the same invoice number and the same amount as an invoice already posted within 120 days is treated as a duplicate, even if the invoice number is formatted differently (for example "INV-5123" and "5123"). Suspected duplicates are blocked for payment (block A) and rejected once confirmed. They are never released to "clear the queue".

### 4.2 Supplier bank details
Payments are made only to the bank account in the supplier master record. An invoice showing a different bank account must never be paid to that account. The AP clerk blocks the invoice for payment (block A) and the change is verified by calling the supplier on the phone number already held in the master record, never a number printed on the invoice or in the requesting email. Only the master data team may change bank details, after that call-back, with a second person approving.

### 4.3 Supplier tax ID
Every invoice must show the supplier's tax identification number when the supplier master record holds one. An invoice without it is not a valid tax invoice. The AP clerk asks the supplier for a corrected invoice before payment.

### 4.4 Separation of duties
The person who creates or changes a supplier master record may not post or release that supplier's invoices. The person who creates a PO may not post the goods receipt for it.

## 5. Exceptions queue and release authority

### 5.1 Working the queue
Blocked invoices are worked oldest first, and in order of severity: critical (fraud risk) first, then high, medium and low. Every release or rejection requires a reason recorded in the system.

### 5.2 Release authority (MRBR)
An AP clerk may release a block when the cause has been resolved and the amount at risk is below $1,000. Releases with an amount at risk of $1,000 or more need the AP supervisor. Blocks for fraud risk (duplicates, bank details) can only be released by the AP supervisor after the verification in section 4 is documented.

### 5.3 Use of AI recommendations
The P2P Copilot may explain an exception and recommend an action. A recommendation is never an approval: a person makes and records every release, rejection or master data change. AI output that cannot be traced to the invoice data or to this policy must be ignored.

## 6. Payment

### 6.1 Payment terms
Invoices are paid according to the payment terms on the PO (for example NT30: net 30 days from invoice date). Early-payment discounts (for example 2/10 NT30) are taken whenever the invoice can be cleared in time.

### 6.2 Payment run
The payment run (F110) executes twice a week. Invoices with a payment block are excluded automatically. Urgent manual payments require the Controller's approval.

### 6.3 GR/IR clearing
Differences on the GR/IR clearing account are reviewed monthly (MR11). Open goods receipts older than 90 days without an invoice are reviewed with the buyer.

## 7. Records and audit

### 7.1 Audit trail
Every posting, block, release, rejection and AI recommendation is recorded in an append-only audit log with the user, time and reason. Records are kept for seven years.

### 7.2 Policy exceptions
Any deviation from this policy requires written approval from the Controller, recorded in the audit log.
