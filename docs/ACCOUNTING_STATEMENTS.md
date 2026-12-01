# Monthly and yearly stock statements

The **Statements** page prepares a statement of modem stores for any month or fiscal year.
Figures come from the stock movement log, which cannot be edited, so any past period can be rebuilt and always gives the same answer.

## Periods

- **Monthly:** a calendar month.
- **Yearly:** a fiscal year. The default runs July to June (`FISCAL_YEAR_START_MONTH=7`), so "FY 2025-26" is 1 July 2025 to 30 June 2026. Set it to `1` for a calendar year.
- Amounts are in `CURRENCY` (default `PKR`).

## What each statement contains

| Section | Purpose |
|---|---|
| Control checks | Roll-forward reconciles; units without cost; issued modems without a signed receipt |
| 1. Roll-forward by category | For each of in stock, in service, faulty, under repair and retired: opening, receipts, transfers in, transfers out, closing, in units and value |
| 2. Total held | Opening, plus receipts, less retirements, equals closing (excluding retired units) |
| 3. Movement analysis | Each kind of movement (issued, returned, repaired, retired) with units and value, plus customer activity |
| 4. Month by month | Yearly statements only: one row per month |
| 5. Closing valuation by model | Units by status and value held, per model |
| 6. Ageing | Units in store by time since receipt, to spot slow-moving stock |
| 7. Write-offs | Every modem retired in the period, with cost, date, who and why |
| 8. Impairment review | Faulty and under-repair units at period end with cost and age |
| Basis of preparation | The accounting policy notes |
| Signatures | Prepared by, checked by, approved by |

## Workflow

1. **Prepare.** An accounts officer or administrator chooses the period and clicks **Prepare statement**. This creates a draft. **Refresh figures** rebuilds it.
2. **Review and print.** Check the control checks, print on A4 landscape, or export CSV for a spreadsheet.
3. **Approve.** After the period has ended, a different administrator clicks **Approve and lock**. The figures are rebuilt one last time and then frozen. An approved statement cannot be edited, regenerated or deleted.

The person who prepared a statement cannot approve it. For a one-person office set `ALLOW_SELF_APPROVAL=true`.
A statement cannot be approved if the roll-forward does not reconcile.

## Roles

| Role | Statements |
|---|---|
| Administrator | Prepare, approve, set costs |
| Accounts officer | Prepare, set costs |
| Store keeper, engineer, auditor | Read, print and export |

## Valuation basis

- **Cost:** each modem is serial-numbered, so cost is the purchase cost of that unit (specific identification). This is the method IAS 2 and IPSAS 12 require for items that are not interchangeable.
- **Lower of cost and net realisable value:** the system does not post write-downs. Section 8 lists the faulty and under-repair units so the finance office can assess them.
- **Missing costs:** units with no cost are counted but carry no value, and the control checks say how many. Fix them before approving.

## Entering costs

- New stock: enter unit cost, supplier and GRN or invoice number on **Receive modem**, or add `unit_cost`, `supplier` and `grn_no` columns to the CSV import.
- Existing stock: on the Statements page, the "Units without a purchase cost" panel lists each model. Enter the cost and click **Apply**. It fills only units that have no cost, and each change is written to the stock log.

## Points for your finance office to confirm

These are accounting policy decisions, not software settings.

1. **Classification.** Modems issued to customers stay the corporation's property. Your finance office decides whether they remain inventory or move to property, plant and equipment (IAS 16 or IPSAS 17) once installed. The statement shows them separately as "In service with customers" so either treatment can be applied.
2. **Fiscal year.** Confirm the July to June year.
3. **Impairment and write-off approval.** Confirm who may authorise retirement of stock and what evidence is needed.
4. **Physical verification.** Standards expect stock to be counted and compared to the records at least yearly. This version does not include a stock-count module. See the roadmap.

This is a management statement built for review by your accountants and auditors. It is not an audited financial statement.
