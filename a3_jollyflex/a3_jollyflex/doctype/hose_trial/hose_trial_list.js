frappe.listview_settings["Hose Trial"] = {
	get_indicator(doc) {
		const color = { Passed: "green", "Approved by customer": "green", Failed: "red", "Awaiting customer feedback": "orange" };
		return [__(doc.outcome), color[doc.outcome] || "gray", `outcome,=,${doc.outcome}`];
	},
};
