// Copyright (c) 2026, Acube Innovations and contributors
// For license information, please see license.txt

frappe.query_reports["Cash Flow Forecast"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.add_months(frappe.datetime.get_today(), 3),
			reqd: 1,
		},
		{
			fieldname: "periodicity",
			label: __("Periodicity"),
			fieldtype: "Select",
			options: ["Weekly", "Monthly"],
			default: "Weekly",
			reqd: 1,
		},
		{
			fieldname: "include_orders",
			label: __("Include unbilled orders"),
			fieldtype: "Check",
			default: 1,
		},
	],
};
