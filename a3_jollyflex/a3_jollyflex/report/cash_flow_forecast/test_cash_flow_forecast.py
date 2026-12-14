from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import getdate

from a3_jollyflex.a3_jollyflex.report.cash_flow_forecast import cash_flow_forecast as cff

D = frappe._dict


def row(due, amount):
	return D(due_date=getdate(due), base_payment_amount=amount)


class TestCashFlowForecast(UnitTestCase):
	def test_spread_fills_latest_terms_first(self):
		rows = [row("2027-01-10", 50), row("2027-02-10", 50)]
		self.assertEqual(cff.spread(100, rows), [(getdate("2027-02-10"), 50), (getdate("2027-01-10"), 50)])
		self.assertEqual(cff.spread(30, rows), [(getdate("2027-02-10"), 30)])  # first term paid
		excess = cff.spread(120, rows)  # more open than the terms: the extra goes on the earliest term
		self.assertEqual(sum(a for d, a in excess if d == getdate("2027-01-10")), 70)
		self.assertEqual(sum(a for _d, a in excess), 120)

	def test_execute(self):
		docs = {
			# INR invoice, two terms of 50, 60 still open: 50 on the later term, 10 on the earlier
			"Sales Invoice": [D(name="SI1", payment_terms_template="T", outstanding_amount=60, party_account_currency="INR", due_date=getdate("2027-01-20"))],
			# order without terms: tentative = delivery date; half billed -> 500 of 1000
			"Sales Order": [D(name="SO1", payment_terms_template=None, base_grand_total=1000, base_rounded_total=0, per_billed=50, advance_paid=0, party_account_currency="INR", conversion_rate=1, delivery_date=getdate("2027-01-25"))],
			# USD invoice, overdue: 10 USD x 80 = 800 in the first week
			"Purchase Invoice": [D(name="PI1", payment_terms_template=None, outstanding_amount=10, party_account_currency="USD", conversion_rate=80, due_date=getdate("2026-12-01"))],
			# order with terms, nothing billed, 100 INR advance paid -> 300 of 400 left
			"Purchase Order": [D(name="PO1", payment_terms_template="T", base_grand_total=400, base_rounded_total=0, per_billed=0, advance_paid=100, party_account_currency="INR", conversion_rate=1, schedule_date=getdate("2027-01-02"))],
		}
		schedules = {
			"Sales Invoice": {"SI1": [row("2027-01-06", 50), row("2027-01-20", 50)]},
			"Purchase Order": {"PO1": [row("2027-01-13", 400)]},
		}
		filters = {"company": "X", "from_date": "2027-01-04", "to_date": "2027-01-31", "periodicity": "Weekly"}
		with (
			patch.object(cff, "get_documents", lambda dt, *a: docs.get(dt, [])),
			patch.object(cff, "get_schedules", lambda dt, names: schedules.get(dt, {})),
			patch.object(frappe, "get_cached_value", lambda *a: "INR"),
		):
			_cols, data, _msg, chart, summary = cff.execute(filters)

		by_week = {str(d["period_start"]): (d["inflow"], d["outflow"]) for d in data}
		self.assertEqual(by_week["2027-01-04"], (10, 800))  # SI's earlier term; overdue PI in the first week
		self.assertEqual(by_week["2027-01-11"], (0, 300))  # PO after advance
		self.assertEqual(by_week["2027-01-18"], (50, 0))  # SI's later term
		self.assertEqual(by_week["2027-01-25"], (500, 0))  # SO tentative date
		self.assertEqual(data[-1]["cumulative"], 560 - 1100)
		self.assertEqual(summary[3]["value"], data[0]["period"])  # shortfall from week one
		self.assertEqual(len(chart["data"]["datasets"]), 2)
