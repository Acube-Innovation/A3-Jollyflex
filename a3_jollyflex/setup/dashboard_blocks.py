"""Jollyflex Insights: a desk module with one workspace per dashboard, on ERPNext's dock.

Shipped as app files (exported once in developer mode by `build_insights`):
  jollyflex_insights/workspace/*    the seven workspaces, each holding one dashboard block
  jollyflex_insights/sidebar/*      the module's sidebar, in this order
  dock/a3_jollyflex/                mounts "Insights" and "Jollyflex" on ERPNext's dock

Created on every migrate by `setup_dashboard_blocks`, because Custom HTML Block is site data:
  one Custom HTML Block per dashboard; it runs public/js/jf_dashboard.bundle.js in the block.
"""

import json

import frappe

MODULE = "Jollyflex Insights"
APP = "a3_jollyflex"

# workspace (Frappe names a workspace by its title, so it must be unique), sidebar label,
# dashboard key (a3_jollyflex.dashboard.MODULES), sidebar icon
INSIGHTS = [
	("Business Overview", "Overview", "overview", "layout-dashboard"),
	("Sales Insights", "Sales", "sales", "trending-up"),
	("CRM and NPD Insights", "CRM & NPD", "crm", "handshake"),
	("Procurement Insights", "Procurement", "procurement", "shopping-cart"),
	("Production Insights", "Production", "production", "factory"),
	("Stores and Quality Insights", "Stores & Quality", "stores", "shield-check"),
	("Accounts Insights", "Accounts", "accounts", "wallet"),
]

# blocks an earlier version put on top of ERPNext's own workspaces; removed on migrate
LEGACY = ["Selling", "CRM", "Buying", "Manufacturing", "Stock", "Accounting"]

SCRIPT = """
const root = root_element.querySelector(".jf-root");
if (window.JollyflexDashboard) new JollyflexDashboard(root, "{key}");
else root.innerHTML = "Dashboard script not loaded, please reload the page.";
"""


def block_name(label):
	return f"Jollyflex {label} Dashboard"


def setup_dashboard_blocks():
	for _workspace, label, key, _icon in INSIGHTS:
		name = block_name(label)
		values = {"html": '<div class="jf-root"></div>', "script": SCRIPT.format(key=key), "style": "", "private": 0}
		if frappe.db.exists("Custom HTML Block", name):
			block = frappe.get_doc("Custom HTML Block", name)
			block.update(values)
			block.save(ignore_permissions=True)
		else:
			frappe.get_doc({"doctype": "Custom HTML Block", "name": name, **values}).insert(ignore_permissions=True, set_name=name)
	remove_legacy_blocks()


def remove_legacy_blocks():
	"""db writes, not save(): saving a standard workspace in developer mode exports it into erpnext."""
	for workspace in LEGACY:
		name = f"Jollyflex {workspace} Dashboard"
		if not frappe.db.exists("Workspace", workspace):
			continue
		content = json.loads(frappe.db.get_value("Workspace", workspace, "content") or "[]")
		kept = [b for b in content if b.get("data", {}).get("custom_block_name") != name]
		if len(kept) != len(content):
			frappe.db.set_value("Workspace", workspace, "content", json.dumps(kept), update_modified=False)
		frappe.db.delete("Workspace Custom Block", {"parent": workspace, "custom_block_name": name})
		if frappe.db.exists("Custom HTML Block", name):
			frappe.delete_doc("Custom HTML Block", name, ignore_permissions=True, force=True)


def build_insights():
	"""Developer mode only: create the workspaces, sidebar and dock so Frappe exports them as app files.

	bench --site <dev site> execute a3_jollyflex.setup.dashboard_blocks.build_insights
	"""
	if not frappe.conf.developer_mode:
		frappe.throw("Run build_insights in developer mode: it writes the app's JSON files.")
	if not frappe.db.exists("Module Def", MODULE):
		frappe.get_doc({"doctype": "Module Def", "module_name": MODULE, "app_name": APP}).insert()
	setup_dashboard_blocks()

	for seq, (workspace, label, _key, icon) in enumerate(INSIGHTS, 1):
		doc = frappe.get_doc("Workspace", workspace) if frappe.db.exists("Workspace", workspace) else frappe.new_doc("Workspace")
		block = block_name(label)
		doc.update(
			{
				"label": workspace,
				"title": workspace,
				"module": MODULE,
				"app": APP,
				"icon": icon,
				"public": 1,
				"standard": 1,
				"sequence_id": seq,
				"content": json.dumps([{"id": f"jf{seq:08d}", "type": "custom_block", "data": {"custom_block_name": block, "col": 12}}]),
			}
		)
		# the desk matches a content block to this row by label, so label must be the block name
		doc.set("custom_blocks", [{"custom_block_name": block, "label": block}])
		doc.save() if not doc.is_new() else doc.insert()

	sidebar = frappe.get_doc("Sidebar", MODULE) if frappe.db.exists("Sidebar", MODULE) else frappe.new_doc("Sidebar")
	sidebar.update({"title": MODULE, "module": MODULE, "app": APP, "header_icon": "insights-soft", "standard": 1})
	sidebar.set(
		"items",
		[
			{"type": "Link", "label": label, "link_type": "Workspace", "link_to": workspace, "icon": icon}
			for workspace, label, _key, icon in INSIGHTS
		],
	)
	if sidebar.is_new():
		sidebar.name = MODULE
		sidebar.insert(set_name=MODULE)
	else:
		sidebar.save()

	dock = frappe.get_doc("Dock", APP) if frappe.db.exists("Dock", APP) else frappe.new_doc("Dock")
	dock.update({"app": APP, "standard": 1, "user": "", "mount_on": "erpnext"})
	dock.set(
		"items",
		[
			{"link_type": "Sidebar", "link_to": MODULE, "title": "Insights", "icon": "insights-soft"},
			{"link_type": "Sidebar", "link_to": "A3 Jollyflex", "title": "Jollyflex", "icon": "jollyflex-soft"},
		],
	)
	dock.save() if not dock.is_new() else dock.insert()
	frappe.db.commit()
