# Copyright (c) 2026, Acube Innovations and contributors
# For license information, please see license.txt

"""Cash Flow Forecast: expected receipts against expected payments, by week or month.

Inflow: outstanding Sales Invoices, plus the unbilled part of Sales Orders.
Outflow: the same for Purchase Invoices and Purchase Orders.
Each document's outstanding amount is placed on its payment-term due dates (the agreed dates);
an order without payment terms falls on its delivery / schedule date (the tentative date).
Amounts due before From Date are shown in the first period (overdue). This is liquidity, not profit.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, add_months, flt, formatdate, get_first_day, getdate

SOURCES = [
	# doctype, direction, kind, tentative date field
	("Sales Invoice", 1, "invoice", None),
	("Sales Order", 1, "order", "delivery_date"),
	("Purchase Invoice", -1, "invoice", None),
	("Purchase Order", -1, "order", "schedule_date"),
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from_date, to_date = getdate(filters.from_date), getdate(filters.to_date)
	if from_date > to_date:
		frappe.throw(_("From Date must be before To Date"))

	periods = get_periods(from_date, to_date, filters.periodicity or "Weekly")
	inflow, outflow = defaultdict(float), defaultdict(float)
	for date, amount in get_cash_lines(filters):
		if date > to_date:
			continue
		start = period_start(max(date, from_date), periods)
		(inflow if amount > 0 else outflow)[start] += abs(amount)

	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	data, cumulative = [], 0.0
	for start, label in periods:
		net = inflow[start] - outflow[start]
		cumulative += net
		data.append(
			{
				"period": label,
				"period_start": start,
				"inflow": inflow[start],
				"outflow": outflow[start],
				"net": net,
				"cumulative": cumulative,
				"currency": currency,
			}
		)

	return get_columns(), data, None, get_chart(data), get_summary(data, currency)


def get_cash_lines(filters) -> list[tuple]:
	"""(date, signed amount in company currency) for every expected receipt (+) and payment (-)."""
	company_currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	lines = []
	for doctype, direction, kind, tentative_field in SOURCES:
		if kind == "order" and not filters.get("include_orders", 1):
			continue
		docs = get_documents(doctype, kind, tentative_field, filters.company)
		schedules = get_schedules(doctype, [d.name for d in docs])
		for doc in docs:
			remaining = get_remaining(doc, kind, company_currency)
			if remaining <= 0:
				continue
			rows = schedules.get(doc.name)
			if kind == "order" and not doc.payment_terms_template:
				rows = None  # no agreed terms: ERPNext's default row is due on the order date
			if not rows:
				rows = [frappe._dict(due_date=doc.get(tentative_field) or doc.get("due_date"), base_payment_amount=remaining)]
			for date, amount in spread(remaining, rows):
				lines.append((getdate(date), direction * amount))
	return lines


def get_documents(doctype, kind, tentative_field, company):
	fields = ["name", "payment_terms_template", "conversion_rate", "party_account_currency"]
	filters = {"docstatus": 1, "company": company}
	if kind == "invoice":
		fields += ["outstanding_amount", "due_date"]
		filters["outstanding_amount"] = [">", 0]
	else:
		fields += ["base_grand_total", "base_rounded_total", "per_billed", "advance_paid", tentative_field]
		filters["per_billed"] = ["<", 100]
		filters["status"] = ["not in", ["Closed", "Completed", "On Hold"]]
	return frappe.get_all(doctype, filters=filters, fields=fields)


def get_schedules(doctype, names) -> dict[str, list]:
	schedules = defaultdict(list)
	if names:
		for row in frappe.get_all(
			"Payment Schedule",
			filters={"parenttype": doctype, "parent": ["in", names]},
			fields=["parent", "due_date", "base_payment_amount"],
			order_by="due_date asc, idx asc",
		):
			schedules[row.parent].append(row)
	return schedules


def get_remaining(doc, kind, company_currency) -> float:
	"""Still to be received / paid, in company currency."""
	if kind == "invoice":
		return to_company_currency(doc.outstanding_amount, doc, company_currency)
	unbilled = flt(doc.base_rounded_total or doc.base_grand_total) * (100 - flt(doc.per_billed)) / 100
	# shortcut: an advance counts only while nothing is billed; once billed, ERPNext normally allocates
	# it to the invoice. Upgrade if partly billed orders carry unallocated advances.
	if not flt(doc.per_billed):
		unbilled -= to_company_currency(doc.advance_paid, doc, company_currency)
	return unbilled


def to_company_currency(amount, doc, company_currency) -> float:
	"""outstanding_amount and advance_paid are in the party account currency."""
	if doc.party_account_currency and doc.party_account_currency != company_currency:
		return flt(amount) * (flt(doc.conversion_rate) or 1)
	return flt(amount)


def spread(remaining: float, rows) -> list[tuple]:
	"""Place `remaining` on the schedule rows, filling the latest due date first.

	Payments settle the earliest terms first, so what is still open belongs to the latest ones.
	"""
	rows = sorted(rows, key=lambda r: getdate(r.due_date))
	placed = []
	for row in reversed(rows):
		amount = min(flt(row.base_payment_amount), remaining)
		if amount > 0:
			placed.append((row.due_date, amount))
			remaining -= amount
	if remaining > 0.005:  # more open than the terms add up to (rounding, write-offs): earliest term
		placed.append((rows[0].due_date, remaining))
	return placed


def get_periods(from_date, to_date, periodicity) -> list[tuple]:
	periods = []
	start = get_first_day(from_date) if periodicity == "Monthly" else add_days(from_date, -from_date.weekday())
	while start <= to_date:
		label = formatdate(start, "MMM yyyy") if periodicity == "Monthly" else _("Week of {0}").format(formatdate(start))
		periods.append((start, label))
		start = add_months(start, 1) if periodicity == "Monthly" else add_days(start, 7)
	return periods


def period_start(date, periods):
	for start, _label in reversed(periods):
		if date >= start:
			return start
	return periods[0][0]


def get_columns():
	return [
		{"fieldname": "period", "label": _("Period"), "fieldtype": "Data", "width": 160},
		{"fieldname": "inflow", "label": _("Expected Receipts"), "fieldtype": "Currency", "options": "currency", "width": 160},
		{"fieldname": "outflow", "label": _("Expected Payments"), "fieldtype": "Currency", "options": "currency", "width": 160},
		{"fieldname": "net", "label": _("Net"), "fieldtype": "Currency", "options": "currency", "width": 140},
		{"fieldname": "cumulative", "label": _("Cumulative Net"), "fieldtype": "Currency", "options": "currency", "width": 160},
		{"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "hidden": 1},
	]


def get_chart(data):
	return {
		"data": {
			"labels": [d["period"] for d in data],
			"datasets": [
				{"name": _("Expected Receipts"), "values": [d["inflow"] for d in data]},
				{"name": _("Expected Payments"), "values": [d["outflow"] for d in data]},
			],
		},
		"type": "line",
		"fieldtype": "Currency",
		"colors": ["#16a34a", "#dc2626"],
	}


def get_summary(data, currency):
	inflow = sum(d["inflow"] for d in data)
	outflow = sum(d["outflow"] for d in data)
	shortfalls = [d for d in data if d["cumulative"] < 0]
	return [
		{"value": inflow, "label": _("Expected Receipts"), "datatype": "Currency", "currency": currency, "indicator": "Green"},
		{"value": outflow, "label": _("Expected Payments"), "datatype": "Currency", "currency": currency, "indicator": "Red"},
		{
			"value": inflow - outflow,
			"label": _("Net"),
			"datatype": "Currency",
			"currency": currency,
			"indicator": "Green" if inflow >= outflow else "Red",
		},
		{
			"value": shortfalls[0]["period"] if shortfalls else _("None"),
			"label": _("First Shortfall"),
			"datatype": "Data",
			"indicator": "Red" if shortfalls else "Green",
		},
	]
