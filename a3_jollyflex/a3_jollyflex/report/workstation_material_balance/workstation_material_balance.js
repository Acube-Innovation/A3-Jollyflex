frappe.query_reports["Workstation Material Balance"] = {
	filters: [
		{ fieldname: "workstation", label: __("Workstation"), fieldtype: "Link", options: "Workstation" },
		{ fieldname: "item_code", label: __("Material"), fieldtype: "Link", options: "Item" },
		{ fieldname: "only_open", label: __("Only material still at workstation"), fieldtype: "Check", default: 1 },
	],
};
