"""Customer samples and free issue material (FIM): a short receipt into the Lab warehouse.

The receipt is a standard Stock Entry (type "FIM Receipt", purpose Material Receipt). The value per
unit defaults to 0, so the stock carries no value until the FIM valuation decision (CUST-08) is made.
A sample that is not in the item master yet becomes a customer-provided item.
"""

import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import flt, nowdate

FIM_ENTRY_TYPE = "FIM Receipt"
SAMPLE_ITEM_GROUP = "Customer Samples"
LAB_WAREHOUSE = "Lab"


def setup_fim():
	if not frappe.db.exists("Stock Entry Type", FIM_ENTRY_TYPE):
		frappe.get_doc(
			{"doctype": "Stock Entry Type", "name": FIM_ENTRY_TYPE, "purpose": "Material Receipt"}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("Item Group", SAMPLE_ITEM_GROUP):
		root = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["is", "not set"]}, "name")
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": SAMPLE_ITEM_GROUP, "parent_item_group": root}
		).insert(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def receive_fim(
	company: str,
	items: str | list,
	customer: str | None = None,
	project: str | None = None,
	opportunity: str | None = None,
	posting_date: str | None = None,
	remarks: str | None = None,
) -> str:
	"""Receive customer samples into the Lab warehouse. Returns the submitted Stock Entry."""
	rows = frappe.parse_json(items) if isinstance(items, str) else items
	rows = [frappe._dict(r) for r in rows or [] if r.get("item_code") or r.get("item_name")]
	if not rows:
		frappe.throw(_("Add at least one sample."))
	if opportunity:
		frappe.has_permission("Opportunity", "read", opportunity, throw=True)
	if project:
		frappe.has_permission("Project", "read", project, throw=True)

	warehouse = get_lab_warehouse(company)
	entry = frappe.new_doc("Stock Entry")
	entry.stock_entry_type = FIM_ENTRY_TYPE
	entry.purpose = "Material Receipt"
	entry.company = company
	entry.project = project
	if posting_date and posting_date != nowdate():
		entry.set_posting_time = 1
		entry.posting_date = posting_date
	entry.remarks = "\n".join(
		filter(None, [_("Customer sample (FIM) for Opportunity {0}").format(opportunity) if opportunity else None, remarks])
	)
	for row in rows:
		if flt(row.qty) <= 0:
			frappe.throw(_("Enter a quantity for {0}.").format(row.item_code or row.item_name))
		rate = flt(row.rate)
		if rate < 0:
			frappe.throw(_("The value per unit cannot be negative."))
		entry.append(
			"items",
			{
				"item_code": row.item_code or create_sample_item(row.item_name, row.uom, customer),
				"qty": flt(row.qty),
				"uom": row.uom or None,
				"t_warehouse": warehouse,
				"basic_rate": rate,
				"allow_zero_valuation_rate": 0 if rate else 1,
				"project": project,
			},
		)
	entry.insert()
	entry.submit()
	return entry.name


def create_sample_item(item_name: str, uom: str | None, customer: str | None) -> str:
	item = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": make_autoname("FIM-.#####"),
			"item_name": item_name.strip()[:140],
			"item_group": SAMPLE_ITEM_GROUP,
			"stock_uom": uom or "Nos",
			"is_stock_item": 1,
			"is_customer_provided_item": 1,
			"customer": customer,
			"is_purchase_item": 0,
			"is_sales_item": 0,
		}
	).insert(ignore_permissions=True)
	return item.name


def get_lab_warehouse(company: str) -> str:
	"""The company's Lab warehouse, created under its root warehouse the first time it is needed."""
	name = frappe.db.get_value("Warehouse", {"company": company, "warehouse_name": LAB_WAREHOUSE, "is_group": 0})
	if name:
		return name
	root = frappe.db.get_value(
		"Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ["is", "not set"]}, "name"
	)
	return (
		frappe.get_doc(
			{"doctype": "Warehouse", "warehouse_name": LAB_WAREHOUSE, "company": company, "parent_warehouse": root}
		)
		.insert(ignore_permissions=True)
		.name
	)
