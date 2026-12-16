frappe.query_reports["Buying Traceability"] = {
	filters: [
		{
			fieldname: "source_type",
			label: __("Source"),
			fieldtype: "Select",
			options: "Opportunity\nSales Order\nMaintenance Schedule",
			default: "Opportunity",
			reqd: 1,
			on_change: () => frappe.query_report.set_filter_value("source_name", ""),
		},
		{ fieldname: "source_name", label: __("Document"), fieldtype: "Dynamic Link", options: "source_type", reqd: 1 },
	],
};
