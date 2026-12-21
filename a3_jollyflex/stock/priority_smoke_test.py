"""Smoke test: an Urgent job card moved in the Gantt view pushes the planned card behind it. Rolls back.

  bench --site jollyflex.localhost execute a3_jollyflex.stock.priority_smoke_test.run
Needs two draft job cards of one work order (made by stock.smoke_test or the Work Order button).
"""

import frappe
from frappe.utils import get_datetime


def run():
	try:
		a, b = frappe.get_all("Job Card", {"docstatus": 0, "status": "Open"}, pluck="name", order_by="name asc", limit=2)
		ws = frappe.db.get_value("Job Card", a, "workstation")
		for name, start, end, station in ((a, "2026-12-18 18:00:00", "2026-12-18 20:00:00", ws), (b, "2026-12-19 08:00:00", "2026-12-19 10:00:00", ws)):
			frappe.db.set_value("Job Card", name, {"workstation": station, "expected_start_date": start, "expected_end_date": end})
			# ERPNext derives the expected dates from the scheduled rows on save, so they must agree
			frappe.db.sql("update `tabJob Card Scheduled Time` set from_time=%s, to_time=%s where parent=%s", (start, end, name))

		# Gantt drag: only a date arrives, the card keeps its time of day (08:00) and moves a day back
		card = frappe.get_doc("Job Card", b)
		card.jf_priority, card.expected_start_date = "Urgent", "2026-12-18 00:00:00"
		card.save()
		assert str(card.expected_start_date) == "2026-12-18 08:00:00", card.expected_start_date
		assert str(card.expected_end_date) == "2026-12-18 10:00:00", card.expected_end_date
		assert "URGENT" in card.subject, card.subject

		# the planned card that it overlaps (18:00-20:00 vs 08:00-10:00 is clear) is untouched ...
		assert str(frappe.db.get_value("Job Card", a, "expected_start_date")) == "2026-12-18 18:00:00"
		# ... drag it onto the planned card: 18:30 start overlaps, the planned card moves to start at the urgent card's end
		card = frappe.get_doc("Job Card", b)
		card.expected_start_date = "2026-12-18 18:30:00"
		card.save()
		moved = frappe.db.get_value("Job Card", a, ["expected_start_date", "expected_end_date"])
		assert get_datetime(moved[0]) == get_datetime(card.expected_end_date), (moved, card.expected_end_date)
		assert (get_datetime(moved[1]) - get_datetime(moved[0])).total_seconds() == 7200, moved  # keeps its length
		print("OK: urgent card", card.expected_start_date, "-", card.expected_end_date, "| pushed card", moved)
	finally:
		frappe.db.rollback()
