// Refuse a scan of stock still waiting for QC on Pick List, Delivery Note and Packing Slip,
// before the line is added (the save-time check is in stock/qc_block.py).
frappe.provide("a3_jollyflex");

if (!a3_jollyflex.qc_scan_patched && erpnext.utils.BarcodeScanner) {
	a3_jollyflex.qc_scan_patched = true;
	const scan_api_call = erpnext.utils.BarcodeScanner.prototype.scan_api_call;
	erpnext.utils.BarcodeScanner.prototype.scan_api_call = function (input, callback) {
		if (!["Pick List", "Delivery Note", "Packing Slip"].includes(this.frm.doctype)) {
			return scan_api_call.call(this, input, callback);
		}
		return frappe
			.call({
				method: "a3_jollyflex.stock.qc_block.scan_check",
				args: { search_value: input, doctype: this.frm.doctype, company: this.frm.doc.company },
			})
			.then(() => scan_api_call.call(this, input, callback));
	};
}
