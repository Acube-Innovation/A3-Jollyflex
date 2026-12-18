frappe.listview_settings["NPD"] = {
	get_indicator(doc) {
		return [__(doc.status), { Open: "orange", Trial: "blue", Completed: "green" }[doc.status], `status,=,${doc.status}`];
	},
};
