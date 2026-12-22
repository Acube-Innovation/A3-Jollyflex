"""Company master data for the print formats: GSTIN, contacts, address and bank account.

Fill-if-empty only, so it never overwrites what the client changes later. Source: Jollyflex's own proforma invoice and quotation PDFs.
SWIFT code is left empty on purpose: the client's proforma shows it mis-typed, to be confirmed with Jollyflex.
"""

import frappe

DETAILS = {
	"tax_id": "32AAGFJ7988N1ZK",
	"phone_no": "+91-484-2655135",
	"email": "sales@jollyflex.net",
	"website": "www.jollyflex.com",
}
ADDRESS = {
	"address_line1": "XVIII/495 B, Plot No. 6, 7 & 8, Rubber Park",
	"address_line2": "Valayanchirangara",
	"city": "Ernakulam",
	"state": "Kerala",
	"pincode": "683556",
	"country": "India",
}
GST_JURISDICTION = "Central Goods and Services Division : Perumbavoor Central Goods and Services Range : Kizhakkambalam."
BANK = {"bank": "South Indian Bank", "branch": "Elamakkara", "account_no": "0532083000000019", "ifsc": "SIBL0000532"}


def setup_company_details():
	for company in frappe.get_all("Company", filters={"name": ["like", "Jollyflex%"]}, pluck="name"):
		doc = frappe.get_doc("Company", company)
		for field, value in DETAILS.items():
			if not doc.get(field):
				doc.set(field, value)
		if not doc.get("jf_gst_jurisdiction"):
			doc.jf_gst_jurisdiction = GST_JURISDICTION
		if not frappe.db.exists("Dynamic Link", {"link_doctype": "Company", "link_name": company, "parenttype": "Address"}):
			frappe.get_doc(
				{"doctype": "Address", "address_title": company, "address_type": "Office", **ADDRESS,
				 "links": [{"link_doctype": "Company", "link_name": company}]}
			).insert(ignore_permissions=True)
		if not doc.default_bank_account:
			if not frappe.db.exists("Bank", BANK["bank"]):
				frappe.get_doc({"doctype": "Bank", "bank_name": BANK["bank"]}).insert(ignore_permissions=True)
			gl = f"{BANK['bank']} - {frappe.db.get_value('Company', company, 'abbr')}"
			if not frappe.db.exists("Account", gl):  # a company bank account needs its ledger account
				parent = frappe.db.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 1}, "name")
				frappe.get_doc({"doctype": "Account", "account_name": BANK["bank"], "parent_account": parent, "company": company,
					"account_type": "Bank"}).insert(ignore_permissions=True)
			account = frappe.get_doc(
				{"doctype": "Bank Account", "account_name": f"{BANK['bank']} - {BANK['branch']}", "bank": BANK["bank"],
				 "is_company_account": 1, "company": company, "account": gl, "bank_account_no": BANK["account_no"], "branch_code": BANK["ifsc"]}
			)
			account.insert(ignore_permissions=True)
			doc.default_bank_account = gl  # Company links the ledger account, the Bank Account record points back to it
		doc.save(ignore_permissions=True)
