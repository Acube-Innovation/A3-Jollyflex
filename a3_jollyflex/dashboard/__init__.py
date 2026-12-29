"""Data for the Jollyflex Insights dashboards (see public/js/jf_dashboard.bundle.js).

Every module function returns the same spec: kpis, trend, breakdowns, ranks, tables. Click targets
("go") are worked out here, so the page only renders. frappe.get_list is used throughout, so each
user sees only what they may read; a module they cannot read shows empty instead of failing.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, flt, get_first_day, getdate, today


# ---------------- query helpers ----------------


def _list(doctype, **kwargs):
	try:
		return frappe.get_list(doctype, **kwargs)
	except frappe.PermissionError:
		return []


def _agg(doctype, filters, func="COUNT", field="*"):
	rows = _list(doctype, fields=[{func: field, "as": "v"}], filters=filters)
	return flt(rows[0]["v"]) if rows else 0


def _group(doctype, field, filters, func="COUNT", value="*", limit=None):
	rows = _list(
		doctype,
		fields=[f"{field} as label", {func: value, "as": "value"}],
		filters=filters,
		group_by=field,
		order_by="value desc",
		limit_page_length=limit or 0,
	)
	return [{"label": r["label"], "value": flt(r["value"])} for r in rows]


def _monthly(doctype, date_field, filters, months, value_field=None):
	# shortcut: buckets rows in Python, fine for a few thousand docs a year; move to SQL GROUP BY if slow.
	totals = dict.fromkeys(months, 0)
	fields = [date_field] + ([value_field] if value_field else [])
	for r in _list(doctype, fields=fields, filters=filters, limit_page_length=0):
		key = getdate(r[date_field]).strftime("%b %Y")
		if key in totals:
			totals[key] += flt(r[value_field]) if value_field else 1
	return list(totals.values())


def _field(field):
	return field.split(".")[-1].strip("`")


def _go(doctype, filters=None, name=None, report=None):
	return {"report": report} if report else {"doctype": doctype, "name": name} if name else {"doctype": doctype, "filters": filters or {}}


# ---------------- spec builders ----------------


def kpi(label, value, go=None, fmt="int", hint=None):
	return {"label": label, "value": value, "fmt": fmt, "go": go, "hint": hint}


def breakdown(title, doctype, field, filters, func="COUNT", value="*", fmt="int", go_doctype=None, go_filters=None):
	"""Donut + legend. go_doctype/go_filters: open another list per slice (e.g. child-table groupings)."""
	rows = _group(doctype, field, filters, func, value)
	for r in rows:
		if r["label"]:
			base = go_filters if go_doctype else filters
			r["go"] = _go(go_doctype or doctype, {**(base or {}), _field(field): r["label"]})
		r["label"] = r["label"] or _("Not Set")
	return {"title": title, "fmt": fmt, "rows": rows}


def rank(title, doctype, field, filters, value, fmt="currency", form=None, func="SUM"):
	"""Top 8 as HTML bars. form: open that doctype's record for the label instead of a filtered list."""
	rows = _group(doctype, field, filters, func, value, limit=8)
	for r in rows:
		if r["label"]:
			r["go"] = _go(form, name=r["label"]) if form else _go(doctype, {**filters, _field(field): r["label"]})
		r["label"] = r["label"] or _("Not Set")
	return {"title": title, "fmt": fmt, "rows": rows}


def table(title, doctype, fields, filters, order_by, limit=8):
	rows = _list(doctype, fields=["name", *fields], filters=filters, order_by=order_by, limit_page_length=limit)
	return {"title": title, "doctype": doctype, "fields": fields, "rows": rows, "go_all": _go(doctype, filters)}


def trend(title, months, series, doctype, date_field, filters, fmt="currency"):
	return {
		"title": title,
		"labels": months,
		"datasets": [{"name": n, "values": v} for n, v in series],
		"fmt": fmt,
		"doctype": doctype,
		"date_field": date_field,
		"filters": filters,
	}


def enabled(setting_doctype, field):
	"""Charts for features switched off on the site are left out instead of showing empty. A switch this ERPNext does not
	have (e.g. operations and job cards before v16.62) means the feature is always on."""
	if not frappe.get_meta(setting_doctype).has_field(field):
		return True
	return bool(frappe.get_cached_value(setting_doctype, setting_doctype, field))


def pct(part, whole):
	return round(part * 100 / whole, 1) if whole else 0


# ---------------- shared pieces ----------------


def _sales_by_line(c, so):
	return breakdown(
		_("Sales by Product Line"),
		"Sales Order",
		"`tabSales Order Item`.item_group",
		so,
		"SUM",
		"`tabSales Order Item`.base_amount",
		fmt="currency",
		go_doctype="Item",
		go_filters={},
	)


def _upcoming_tenders(c):
	return table(
		_("Upcoming Tender Due Dates"),
		"Opportunity",
		["party_name", "tender_no", "tender_due_date", "status"],
		{"company": c, "tender_no": ["is", "set"], "tender_due_date": [">=", today()], "status": ["not in", ["Lost", "Closed", "Converted"]]},
		"tender_due_date asc",
	)


# ---------------- one function per dashboard ----------------


def overview(c, p, months):
	so = {"company": c, "docstatus": 1, "transaction_date": p}
	po = {"company": c, "docstatus": 1, "transaction_date": p}
	warehouses = _warehouses(c)
	return {
		"kpis": [
			kpi(_("Sales Orders"), _agg("Sales Order", so, "SUM", "base_grand_total"), _go("Sales Order", so), "currency"),
			kpi(_("Purchases"), _agg("Purchase Order", po, "SUM", "base_grand_total"), _go("Purchase Order", po), "currency"),
			kpi(_("Stock Value"), _agg("Bin", {"warehouse": ["in", warehouses]}, "SUM", "stock_value"), _go(None, report="Stock Balance"), "currency"),
			kpi(
				_("Receivable"),
				_agg("Sales Invoice", {"company": c, "docstatus": 1, "outstanding_amount": [">", 0]}, "SUM", "outstanding_amount"),
				_go(None, report="Accounts Receivable"),
				"currency",
			),
			kpi(
				_("Open NPD Enquiries"),
				_agg("Opportunity", {"company": c, "opportunity_type": "NPD", "status": "Open"}),
				_go("Opportunity", {"company": c, "opportunity_type": "NPD", "status": "Open"}),
			),
			kpi(
				_("Orders Awaiting TC"),
				_agg("Sales Order", {"company": c, "docstatus": 0, "workflow_state": "Awaiting TC"}),
				_go("Sales Order", {"company": c, "workflow_state": "Awaiting TC"}),
			),
			kpi(
				_("GRNs Awaiting QI"),
				_agg("Purchase Receipt", {"company": c, "docstatus": 0}),
				_go("Purchase Receipt", {"company": c, "docstatus": 0}),
			),
			kpi(
				_("Work Orders in Process"),
				_agg("Work Order", {"company": c, "docstatus": 1, "status": "In Process"}),
				_go("Work Order", {"company": c, "status": "In Process"}),
			),
		],
		"trend": trend(
			_("Sales vs Purchases"),
			months,
			[
				(_("Sales Orders"), _monthly("Sales Order", "transaction_date", so, months, "base_grand_total")),
				(_("Purchase Orders"), _monthly("Purchase Order", "transaction_date", po, months, "base_grand_total")),
			],
			"Sales Order",
			"transaction_date",
			{"company": c, "docstatus": 1},
		),
		"breakdowns": [
			_sales_by_line(c, so),
			breakdown(_("Enquiries: NPD vs RPD"), "Opportunity", "opportunity_type", {"company": c, "transaction_date": p}),
		],
		"ranks": [
			rank(_("Top Customers"), "Sales Order", "customer", so, "base_grand_total", form="Customer"),
			rank(_("Top Suppliers"), "Purchase Order", "supplier", po, "base_grand_total", form="Supplier"),
		],
		"tables": [
			table(
				_("Recent Sales Orders"),
				"Sales Order",
				["customer", "transaction_date", "base_grand_total", "workflow_state"],
				{"company": c},
				"transaction_date desc",
			),
			_upcoming_tenders(c),
		],
	}


def sales(c, p, months):
	so = {"company": c, "docstatus": 1, "transaction_date": p}
	si = {"company": c, "docstatus": 1, "posting_date": p}
	qtn = {"company": c, "docstatus": 1, "transaction_date": p}
	value, count = _agg("Sales Order", so, "SUM", "base_grand_total"), _agg("Sales Order", so)
	quotes = _agg("Quotation", qtn)
	ordered = _agg("Quotation", {**qtn, "status": ["in", ["Ordered", "Partially Ordered"]]})
	to_deliver = {**so, "status": ["in", ["To Deliver and Bill", "To Deliver"]]}
	return {
		"kpis": [
			kpi(_("Order Value"), value, _go("Sales Order", so), "currency"),
			kpi(_("Sales Orders"), count, _go("Sales Order", so)),
			kpi(_("Avg Order Value"), value / count if count else 0, fmt="currency"),
			kpi(_("Invoiced"), _agg("Sales Invoice", si, "SUM", "base_grand_total"), _go("Sales Invoice", si), "currency"),
			kpi(_("To Deliver"), _agg("Sales Order", to_deliver), _go("Sales Order", to_deliver)),
			kpi(
				_("Awaiting TC"),
				_agg("Sales Order", {"company": c, "docstatus": 0, "workflow_state": "Awaiting TC"}),
				_go("Sales Order", {"company": c, "workflow_state": "Awaiting TC"}),
				hint=_("NPD Trial items need Technical Confirmation"),
			),
			kpi(_("Quotations"), quotes, _go("Quotation", qtn)),
			kpi(_("Quote → Order"), pct(ordered, quotes), _go("Quotation", {**qtn, "status": "Ordered"}), "percent", hint=_("quotations that became orders")),
		],
		"trend": trend(
			_("Orders vs Invoices"),
			months,
			[
				(_("Sales Orders"), _monthly("Sales Order", "transaction_date", so, months, "base_grand_total")),
				(_("Sales Invoices"), _monthly("Sales Invoice", "posting_date", si, months, "base_grand_total")),
			],
			"Sales Order",
			"transaction_date",
			{"company": c, "docstatus": 1},
		),
		"breakdowns": [
			_sales_by_line(c, so),
			breakdown(
				_("Sales by Customer Group"), "Sales Order", "customer_group", so, "SUM", "base_grand_total", fmt="currency"
			),
			breakdown(_("Quotations: Firm vs Budgetary"), "Quotation", "quotation_type", qtn),
			breakdown(_("Orders by Approval State"), "Sales Order", "workflow_state", {"company": c, "docstatus": ["<", 2], "transaction_date": p}),
		],
		"ranks": [
			rank(_("Top Customers"), "Sales Order", "customer", so, "base_grand_total", form="Customer"),
			rank(_("Top Products"), "Sales Order", "`tabSales Order Item`.item_code", so, "`tabSales Order Item`.base_amount", form="Item"),
		],
		"tables": [
			table(
				_("Recent Sales Orders"),
				"Sales Order",
				["customer", "transaction_date", "base_grand_total", "workflow_state"],
				{"company": c},
				"transaction_date desc",
			),
			table(
				_("Late Deliveries"),
				"Sales Order",
				["customer", "delivery_date", "base_grand_total", "status"],
				{"company": c, "docstatus": 1, "delivery_date": ["<", today()], "status": ["in", ["To Deliver and Bill", "To Deliver"]]},
				"delivery_date asc",
			),
		],
	}


def crm(c, p, months):
	opp = {"company": c, "transaction_date": p}
	lead = {"company": c, "creation": p}
	opps = _agg("Opportunity", opp)
	open_opp = {"company": c, "status": "Open"}
	return {
		"kpis": [
			kpi(_("New Leads"), _agg("Lead", lead), _go("Lead", lead)),
			kpi(_("Enquiries"), opps, _go("Opportunity", opp)),
			kpi(_("NPD Enquiries"), _agg("Opportunity", {**opp, "opportunity_type": "NPD"}), _go("Opportunity", {**opp, "opportunity_type": "NPD"}), hint=_("new development")),
			kpi(_("RPD Enquiries"), _agg("Opportunity", {**opp, "opportunity_type": "RPD"}), _go("Opportunity", {**opp, "opportunity_type": "RPD"}), hint=_("regular products")),
			kpi(_("Open Pipeline"), _agg("Opportunity", open_opp, "SUM", "base_opportunity_amount"), _go("Opportunity", open_opp), "currency"),
			kpi(
				_("Open Tenders"),
				_agg("Opportunity", {**open_opp, "tender_no": ["is", "set"]}),
				_go("Opportunity", {**open_opp, "tender_no": ["is", "set"]}),
			),
			kpi(
				_("R&D Projects Open"),
				_agg("Project", {"company": c, "opportunity": ["is", "set"], "status": "Open"}),
				_go("Project", {"company": c, "opportunity": ["is", "set"], "status": "Open"}),
			),
			kpi(
				_("FIM / Samples In"),
				_agg("Stock Entry", {"company": c, "docstatus": 1, "stock_entry_type": "FIM Receipt", "posting_date": p}),
				_go("Stock Entry", {"company": c, "stock_entry_type": "FIM Receipt"}),
			),
		],
		"trend": trend(
			_("Leads vs Enquiries"),
			months,
			[
				(_("Leads"), _monthly("Lead", "creation", lead, months)),
				(_("Enquiries"), _monthly("Opportunity", "transaction_date", opp, months)),
			],
			"Opportunity",
			"transaction_date",
			{"company": c},
			fmt="int",
		),
		"breakdowns": [
			breakdown(_("Enquiries by Sales Stage"), "Opportunity", "sales_stage", opp),
			breakdown(_("NPD vs RPD"), "Opportunity", "opportunity_type", opp),
			breakdown(_("Enquiry Status"), "Opportunity", "status", opp),
			breakdown(_("Quotations by Price Source"), "Quotation", "price_source", {"company": c, "docstatus": 1, "transaction_date": p}),
			breakdown(_("Leads by Source"), "Lead", "utm_source", lead),
			breakdown(_("Leads by Status"), "Lead", "status", lead),
		],
		"ranks": [
			rank(_("Open Pipeline by Customer"), "Opportunity", "party_name", open_opp, "base_opportunity_amount"),
		],
		"tables": [
			_upcoming_tenders(c),
			table(
				_("R&D Projects (NPD)"),
				"Project",
				["opportunity", "customer", "percent_complete", "status"],
				{"company": c, "opportunity": ["is", "set"]},
				"creation desc",
			),
		],
	}


def procurement(c, p, months):
	po = {"company": c, "docstatus": 1, "transaction_date": p}
	pi = {"company": c, "docstatus": 1, "posting_date": p}
	mr = {"company": c, "docstatus": ["<", 2], "transaction_date": p}
	sco = {"company": c, "docstatus": 1, "transaction_date": p}
	to_receive = {**po, "status": ["in", ["To Receive and Bill", "To Receive"]]}
	pending_mr = {"company": c, "docstatus": 1, "status": ["in", ["Pending", "Partially Ordered"]]}
	return {
		"kpis": [
			kpi(_("Purchase Value"), _agg("Purchase Order", po, "SUM", "base_grand_total"), _go("Purchase Order", po), "currency"),
			kpi(_("Purchase Orders"), _agg("Purchase Order", po), _go("Purchase Order", po)),
			kpi(_("To Receive"), _agg("Purchase Order", to_receive), _go("Purchase Order", to_receive)),
			kpi(_("Pending Requests"), _agg("Material Request", pending_mr), _go("Material Request", pending_mr)),
			kpi(
				_("RFQs Sent"),
				_agg("Request for Quotation", {"company": c, "docstatus": 1, "transaction_date": p}),
				_go("Request for Quotation", {"company": c, "docstatus": 1}),
			),
			kpi(
				_("Open Job Work Orders"),
				_agg("Subcontracting Order", {"company": c, "docstatus": 1, "status": ["not in", ["Completed", "Closed"]]}),
				_go("Subcontracting Order", {"company": c, "docstatus": 1}),
			),
			kpi(
				_("Mixing Instructions Issued"),
				_agg("Mixing Instruction", {"company": c, "status": "Issued"}),
				_go("Mixing Instruction", {"company": c, "status": "Issued"}),
			),
			kpi(_("Purchase Invoiced"), _agg("Purchase Invoice", pi, "SUM", "base_grand_total"), _go("Purchase Invoice", pi), "currency"),
		],
		"trend": trend(
			_("Purchase Orders vs Invoices"),
			months,
			[
				(_("Purchase Orders"), _monthly("Purchase Order", "transaction_date", po, months, "base_grand_total")),
				(_("Purchase Invoices"), _monthly("Purchase Invoice", "posting_date", pi, months, "base_grand_total")),
			],
			"Purchase Order",
			"transaction_date",
			{"company": c, "docstatus": 1},
		),
		"breakdowns": [
			breakdown(_("Requests by Department"), "Material Request", "jf_requesting_department", mr),
			breakdown(_("Requests by Purpose"), "Material Request", "material_request_type", mr),
			breakdown(_("Purchase Orders by Status"), "Purchase Order", "status", po),
			breakdown(_("Job Work Orders by Status"), "Subcontracting Order", "status", sco),
		],
		"ranks": [
			rank(_("Top Suppliers"), "Purchase Order", "supplier", po, "base_grand_total", form="Supplier"),
			rank(
				_("Top Purchased Materials"),
				"Purchase Order",
				"`tabPurchase Order Item`.item_code",
				po,
				"`tabPurchase Order Item`.base_amount",
				form="Item",
			),
		],
		"tables": [
			table(
				_("Recent Purchase Orders"),
				"Purchase Order",
				["supplier", "transaction_date", "base_grand_total", "status"],
				{"company": c},
				"transaction_date desc",
			),
			table(
				_("Mixing Instructions"),
				"Mixing Instruction",
				["subcontracting_order", "item_code", "qty", "status"],
				{"company": c},
				"creation desc",
			),
		],
	}


def production(c, p, months):
	wo = {"company": c, "docstatus": ["<", 2], "planned_start_date": p}
	jc = {"company": c, "docstatus": ["<", 2], "posting_date": p}
	planned, produced = _agg("Work Order", wo, "SUM", "qty"), _agg("Work Order", wo, "SUM", "produced_qty")
	job_cards = enabled("Manufacturing Settings", "enable_operations_and_job_cards")
	return {
		"kpis": [
			kpi(_("Work Orders"), _agg("Work Order", wo), _go("Work Order", wo)),
			kpi(_("In Process"), _agg("Work Order", {**wo, "status": "In Process"}), _go("Work Order", {**wo, "status": "In Process"})),
			kpi(_("Not Started"), _agg("Work Order", {**wo, "status": "Not Started"}), _go("Work Order", {**wo, "status": "Not Started"})),
			kpi(_("Completed"), _agg("Work Order", {**wo, "status": "Completed"}), _go("Work Order", {**wo, "status": "Completed"})),
			kpi(_("Planned Qty"), planned, _go("Work Order", wo)),
			kpi(_("Produced Qty"), produced, _go("Work Order", wo)),
			kpi(_("Plan Achieved"), pct(produced, planned), fmt="percent"),
			kpi(
				_("Open Job Cards"),
				_agg("Job Card", {"company": c, "status": ["in", ["Open", "Work In Progress"]]}),
				_go("Job Card", {"company": c, "status": "Open"}),
			)
			if job_cards
			else kpi(_("Active BOMs"), _agg("BOM", {"company": c, "is_active": 1, "docstatus": 1}), _go("BOM", {"company": c, "is_active": 1})),
		],
		"trend": trend(
			_("Planned vs Produced Qty"),
			months,
			[
				(_("Planned"), _monthly("Work Order", "planned_start_date", wo, months, "qty")),
				(_("Produced"), _monthly("Work Order", "planned_start_date", wo, months, "produced_qty")),
			],
			"Work Order",
			"planned_start_date",
			{"company": c},
			fmt="int",
		),
		"breakdowns": [
			breakdown(_("Work Orders by Status"), "Work Order", "status", wo),
			*(
				[breakdown(_("Job Cards by Status"), "Job Card", "status", jc), breakdown(_("Job Cards by Workstation"), "Job Card", "workstation", jc)]
				if job_cards
				else []  # "Most Produced" ranking already covers produced qty
			),
			breakdown(_("Mixing Instructions by Status"), "Mixing Instruction", "status", {"company": c, "creation": p}),
		],
		"ranks": [
			rank(_("Top Products Made (qty)"), "Work Order", "production_item", wo, "qty", fmt="int", form="Item"),
			rank(_("Most Produced (done)"), "Work Order", "production_item", {**wo, "status": "Completed"}, "produced_qty", fmt="int", form="Item"),
		],
		"tables": [
			table(
				_("Recent Work Orders"),
				"Work Order",
				["production_item", "planned_start_date", "qty", "status"],
				{"company": c},
				"planned_start_date desc",
			),
			table(
				_("Overdue Work Orders"),
				"Work Order",
				["production_item", "planned_end_date", "qty", "status"],
				{"company": c, "docstatus": 1, "planned_end_date": ["<", today()], "status": ["in", ["Not Started", "In Process"]]},
				"planned_end_date asc",
			),
		],
	}


def _warehouses(c):
	return _list("Warehouse", filters={"company": c, "is_group": 0}, pluck="name") or [""]


def stores(c, p, months):
	warehouses = _warehouses(c)
	bins = {"warehouse": ["in", warehouses]}
	restricted = [w for w in warehouses if w.startswith("Restricted Store")] or [""]
	unrestricted = [w for w in warehouses if w.startswith("Unrestricted Store")] or [""]
	se = {"company": c, "docstatus": 1, "posting_date": p}
	qi = {"company": c, "docstatus": 1, "report_date": p}
	return {
		"kpis": [
			kpi(_("Stock Value"), _agg("Bin", bins, "SUM", "stock_value"), _go(None, report="Stock Balance"), "currency"),
			kpi(
				_("Restricted Store"),
				_agg("Bin", {"warehouse": ["in", restricted]}, "SUM", "stock_value"),
				_go(None, report="Stock Balance"),
				"currency",
				hint=_("received, awaiting quality release"),
			),
			kpi(_("Unrestricted Store"), _agg("Bin", {"warehouse": ["in", unrestricted]}, "SUM", "stock_value"), _go(None, report="Stock Balance"), "currency"),
			kpi(_("GRNs Awaiting QI"), _agg("Purchase Receipt", {"company": c, "docstatus": 0}), _go("Purchase Receipt", {"company": c, "docstatus": 0})),
			kpi(_("QI Accepted"), _agg("Quality Inspection", {**qi, "status": "Accepted"}), _go("Quality Inspection", {**qi, "status": "Accepted"})),
			kpi(_("QI Rejected"), _agg("Quality Inspection", {**qi, "status": "Rejected"}), _go("Quality Inspection", {**qi, "status": "Rejected"})),
			kpi(
				_("Released to Store"),
				_agg("Stock Entry", {**se, "jf_quality_inspection": ["is", "set"]}),
				_go("Stock Entry", {**se, "jf_quality_inspection": ["is", "set"]}),
			),
			kpi(_("Short Items"), _agg("Bin", {**bins, "projected_qty": ["<", 0]}), _go(None, report="Stock Projected Qty"), hint=_("projected qty below zero")),
		],
		"trend": trend(
			_("Goods Received vs Dispatched (value)"),
			months,
			[
				(_("Received"), _monthly("Purchase Receipt", "posting_date", se, months, "base_net_total")),
				(_("Dispatched"), _monthly("Delivery Note", "posting_date", se, months, "base_net_total")),
			],
			"Stock Ledger Entry",
			"posting_date",
			{"company": c, "is_cancelled": 0},
		),
		"breakdowns": [
			breakdown(_("Quality Inspections"), "Quality Inspection", "status", qi),
			breakdown(_("Stock Entries by Type"), "Stock Entry", "stock_entry_type", se),
			*([breakdown(_("Batches by Origin"), "Batch", "jf_origin", {"creation": p})] if enabled("Stock Settings", "enable_serial_and_batch_no_for_item") else []),
			breakdown(_("Inspections by Type"), "Quality Inspection", "inspection_type", qi),
		],
		"ranks": [
			rank(_("Stock Value by Warehouse"), "Bin", "warehouse", bins, "stock_value", form="Warehouse"),
			rank(_("Top Items by Stock Value"), "Bin", "item_code", bins, "stock_value", form="Item"),
		],
		"tables": [
			table(
				_("Recent Quality Inspections"),
				"Quality Inspection",
				["reference_name", "item_code", "report_date", "status"],
				{"company": c},
				"report_date desc",
			),
			table(
				_("GRNs Awaiting Inspection"),
				"Purchase Receipt",
				["supplier", "posting_date", "base_grand_total", "status"],
				{"company": c, "docstatus": 0},
				"posting_date asc",
			),
		],
	}


def accounts(c, p, months):
	si = {"company": c, "docstatus": 1, "posting_date": p}
	pi = {"company": c, "docstatus": 1, "posting_date": p}
	pe = {"company": c, "docstatus": 1, "posting_date": p}
	open_si = {"company": c, "docstatus": 1, "outstanding_amount": [">", 0]}
	open_pi = {"company": c, "docstatus": 1, "outstanding_amount": [">", 0]}
	overdue = {**open_si, "due_date": ["<", today()]}
	return {
		"kpis": [
			kpi(_("Receivable"), _agg("Sales Invoice", open_si, "SUM", "outstanding_amount"), _go(None, report="Accounts Receivable"), "currency"),
			kpi(_("Overdue"), _agg("Sales Invoice", overdue, "SUM", "outstanding_amount"), _go("Sales Invoice", overdue), "currency"),
			kpi(_("Payable"), _agg("Purchase Invoice", open_pi, "SUM", "outstanding_amount"), _go(None, report="Accounts Payable"), "currency"),
			kpi(_("Sales Invoiced"), _agg("Sales Invoice", si, "SUM", "base_grand_total"), _go("Sales Invoice", si), "currency"),
			kpi(_("Purchase Invoiced"), _agg("Purchase Invoice", pi, "SUM", "base_grand_total"), _go("Purchase Invoice", pi), "currency"),
			kpi(
				_("Received"),
				_agg("Payment Entry", {**pe, "payment_type": "Receive"}, "SUM", "base_paid_amount"),
				_go("Payment Entry", {**pe, "payment_type": "Receive"}),
				"currency",
			),
			kpi(
				_("Paid"),
				_agg("Payment Entry", {**pe, "payment_type": "Pay"}, "SUM", "base_paid_amount"),
				_go("Payment Entry", {**pe, "payment_type": "Pay"}),
				"currency",
			),
		],
		"trend": trend(
			_("Sales vs Purchase Invoices"),
			months,
			[
				(_("Sales Invoices"), _monthly("Sales Invoice", "posting_date", si, months, "base_grand_total")),
				(_("Purchase Invoices"), _monthly("Purchase Invoice", "posting_date", pi, months, "base_grand_total")),
			],
			"Sales Invoice",
			"posting_date",
			{"company": c, "docstatus": 1},
		),
		"breakdowns": [
			_ageing(c, open_si),
			breakdown(_("Sales Invoices by Status"), "Sales Invoice", "status", si),
			breakdown(_("Payments by Mode"), "Payment Entry", "mode_of_payment", pe, "SUM", "base_paid_amount", fmt="currency"),
		],
		"ranks": [
			rank(_("Top Debtors"), "Sales Invoice", "customer", open_si, "outstanding_amount", form="Customer"),
			rank(_("Top Creditors"), "Purchase Invoice", "supplier", open_pi, "outstanding_amount", form="Supplier"),
		],
		"tables": [
			table(
				_("Overdue Invoices"),
				"Sales Invoice",
				["customer", "due_date", "outstanding_amount", "status"],
				overdue,
				"due_date asc",
			),
			table(
				_("Recent Payments"),
				"Payment Entry",
				["party", "posting_date", "base_paid_amount", "payment_type"],
				{"company": c},
				"posting_date desc",
			),
		],
	}


def _ageing(c, open_si):
	"""Receivable ageing by days past due, each bucket opening its invoices."""
	t = getdate(today())
	buckets = [(_("Not due"), None, -1), ("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("90+", 91, None)]
	rows = []
	for label, lo, hi in buckets:
		if lo is None:  # due today or later
			due = [">=", t]
		elif hi is None:
			due = ["<=", add_days(t, -lo)]
		else:
			due = ["between", [add_days(t, -hi), add_days(t, -lo)]]
		f = {**open_si, "due_date": due}
		value = _agg("Sales Invoice", f, "SUM", "outstanding_amount")
		if value:
			rows.append({"label": label, "value": value, "go": _go("Sales Invoice", f)})
	return {"title": _("Receivable Ageing (days past due)"), "fmt": "currency", "rows": rows}


MODULES = {
	"overview": overview,
	"sales": sales,
	"crm": crm,
	"procurement": procurement,
	"production": production,
	"stores": stores,
	"accounts": accounts,
}


@frappe.whitelist()
def get_module_data(module: str, company: str | None = None, from_date: str | None = None, to_date: str | None = None):
	if module not in MODULES:
		frappe.throw(_("Unknown dashboard {0}").format(module))
	company = company or frappe.defaults.get_user_default("company")
	to_date = getdate(to_date or today())
	from_date = getdate(from_date or get_first_day(add_months(to_date, -11)))
	if from_date > to_date:
		frappe.throw(_("From Date must be before To Date"))

	months, d = [], get_first_day(from_date)
	while d <= to_date:
		months.append(d.strftime("%b %Y"))
		d = add_months(d, 1)

	data = MODULES[module](company, ["between", [from_date, to_date]], months)
	data.update(
		company=company,
		currency=frappe.get_cached_value("Company", company, "default_currency") if company else None,
	)
	return data
