app_name = "a3_jollyflex"
app_title = "A3 Jollyflex"
app_publisher = "Acube Innovations"
app_description = "Jolly Flex business application for ERPNext"
app_email = "saaspurchases@acube.co"
app_license = "mit"

# Apps
# ------------------

required_apps = ["frappe/erpnext"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "a3_jollyflex",
# 		"logo": "/assets/a3_jollyflex/logo.png",
# 		"title": "A3 Jollyflex",
# 		"route": "/a3_jollyflex",
# 		"has_permission": "a3_jollyflex.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = "jf_desk.bundle.css"
# app_include_js = "/assets/a3_jollyflex/js/a3_jollyflex.js"
# red & white module dashboards shown inside the ERPNext workspaces
app_include_js = "jf_dashboard.bundle.js"
app_include_icons = ["/assets/a3_jollyflex/icons/jollyflex-icons.svg"]

# include js, css files in header of web template
# web_include_css = "/assets/a3_jollyflex/css/a3_jollyflex.css"
# web_include_js = "/assets/a3_jollyflex/js/a3_jollyflex.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "a3_jollyflex/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
doctype_js = {
	"Project": "public/js/fim_receipt.js",
	"Opportunity": ["public/js/fim_receipt.js", "public/js/opportunity.js"],
	"Quality Inspection": "public/js/buying.js",
	"Job Card": "public/js/job_card.js",
	"Subcontracting Order": "public/js/buying.js",
	"Pick List": "public/js/qc_scan.js",
	"Delivery Note": "public/js/qc_scan.js",
	"Packing Slip": "public/js/qc_scan.js",
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "a3_jollyflex/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
	"methods": [
		"a3_jollyflex.print_utils.group_by_family",
		"a3_jollyflex.print_utils.total_qty_by_uom",
		"a3_jollyflex.print_utils.compound_recipe",
		"a3_jollyflex.print_utils.fmt_weight",
		"a3_jollyflex.print_utils.company_header",
		"a3_jollyflex.print_utils.code128_svg",
		"a3_jollyflex.print_utils.qr_svg",
		"a3_jollyflex.print_utils.fg_label_rows",
	],
}
# jinja = {
# 	"methods": "a3_jollyflex.utils.jinja_methods",
# 	"filters": "a3_jollyflex.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "a3_jollyflex.install.before_install"
# after_install = "a3_jollyflex.install.after_install"
after_install = [
	"a3_jollyflex.setup.custom_fields.create_custom_fields",
	"a3_jollyflex.setup.npd.setup_npd",
	"a3_jollyflex.stock.fim.setup_fim",
	"a3_jollyflex.buying.stores.setup_stores",
	"a3_jollyflex.setup.manufacturing.setup_manufacturing",
	"a3_jollyflex.setup.quality.setup_quality",
]
after_migrate = [
	"a3_jollyflex.setup.custom_fields.create_custom_fields",
	"a3_jollyflex.setup.company.setup_company_details",
	"a3_jollyflex.setup.product_lines.setup_product_lines",
	"a3_jollyflex.stock.job_card_priority.setup_kanban",
	"a3_jollyflex.setup.npd.setup_npd",
	"a3_jollyflex.stock.fim.setup_fim",
	"a3_jollyflex.buying.stores.setup_stores",
	"a3_jollyflex.setup.manufacturing.setup_manufacturing",
	"a3_jollyflex.setup.quality.setup_quality",
	"a3_jollyflex.setup.dashboard_blocks.setup_dashboard_blocks",
]

# Owned by the app: re-applied on every migrate, edits made on the site are overwritten.
fixtures = [
	{"dt": "Opportunity Type", "filters": [["name", "in", ["NPD", "RPD"]]]},
	{
		"dt": "Sales Stage",
		"filters": [
			[
				"name",
				"in",
				[
					"Enquiry received",
					"Qualified",
					"R&D sample in progress",
					"Quotation sent",
					"Awaiting customer feedback / TC",
					"Negotiation",
				],
			]
		],
	},
	{"dt": "Price List", "filters": [["name", "in", ["NPD Estimate", "Sample", "Export Selling"]]]},
	{"dt": "Workflow State", "filters": [["name", "in", ["Draft", "Awaiting TC", "Approved", "Cancelled"]]]},
	{
		"dt": "Workflow Action Master",
		"filters": [["name", "in", ["Submit", "Send for TC", "Approve", "Reject", "Cancel"]]],
	},
	{"dt": "Workflow", "filters": [["name", "in", ["Sales Order Approval"]]]},
	{"dt": "Report", "filters": [["name", "in", ["Enquiry Register", "NPD Register", "Hose Trial Index"]]]},
]

# Uninstallation
# ------------

# before_uninstall = "a3_jollyflex.uninstall.before_uninstall"
# after_uninstall = "a3_jollyflex.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "a3_jollyflex.utils.before_app_install"
# after_app_install = "a3_jollyflex.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "a3_jollyflex.utils.before_app_uninstall"
# after_app_uninstall = "a3_jollyflex.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "a3_jollyflex.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "a3_jollyflex.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "a3_jollyflex.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["a3_jollyflex.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Item": {"validate": "a3_jollyflex.stock.item_brand.validate"},
	"Lead": {"before_insert": "a3_jollyflex.crm.lead.before_insert"},
	"Opportunity": {
		"validate": "a3_jollyflex.crm.opportunity.validate",
		"on_update": "a3_jollyflex.crm.opportunity.on_update",
	},
	"Quotation": {
		"autoname": "a3_jollyflex.crm.quotation.autoname",
		"validate": "a3_jollyflex.crm.quotation.validate",
	},
	"Sales Order": {
		"on_update": "a3_jollyflex.crm.sales_order.on_update",
		"before_submit": "a3_jollyflex.crm.sales_order.before_submit",
	},
	"Project": {
		"validate": "a3_jollyflex.a3_jollyflex.doctype.npd.npd.clear_stale_project_cache",
		"after_insert": "a3_jollyflex.a3_jollyflex.doctype.npd.npd.set_project_end_date",
	},
	"BOM": {
		"before_validate": "a3_jollyflex.stock.bom.before_validate",
		"after_insert": "a3_jollyflex.a3_jollyflex.doctype.npd.npd.add_trial_bom",
	},
	"Material Request": {
		"validate": "a3_jollyflex.buying.material_request.validate",
	},
	"Purchase Receipt": {
		"validate": "a3_jollyflex.stock.compound_qc.validate",
		"before_submit": "a3_jollyflex.stock.receipt_tag.before_submit",
	},
	"Subcontracting Receipt": {"validate": "a3_jollyflex.stock.compound_qc.validate"},
	"Stock Entry": {"validate": "a3_jollyflex.stock.compound_qc.validate"},
	"Packing Slip": {"validate": "a3_jollyflex.stock.qc_block.validate"},
	"Job Card": {
		"before_validate": [
			"a3_jollyflex.stock.job_card_priority.before_validate",
			"a3_jollyflex.stock.job_card_stock.before_validate",
		],
		"on_update": "a3_jollyflex.stock.job_card_priority.on_update",
		"on_update_after_submit": "a3_jollyflex.stock.job_card_stock.on_update_after_submit",
	},
	"Pick List": {"validate": "a3_jollyflex.stock.qc_block.validate"},
	"Delivery Note": {"validate": "a3_jollyflex.stock.qc_block.validate"},
	"Work Order": {
		# before ERPNext's validate, which sizes required materials and operations from Qty
		"before_validate": "a3_jollyflex.stock.work_order.before_validate",
	},
}

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"a3_jollyflex.tasks.all"
# 	],
# 	"daily": [
# 		"a3_jollyflex.tasks.daily"
# 	],
# 	"hourly": [
# 		"a3_jollyflex.tasks.hourly"
# 	],
# 	"weekly": [
# 		"a3_jollyflex.tasks.weekly"
# 	],
# 	"monthly": [
# 		"a3_jollyflex.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "a3_jollyflex.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "a3_jollyflex.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
override_doctype_dashboards = {
	"Opportunity": "a3_jollyflex.crm.opportunity.get_dashboard_data",
}

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["a3_jollyflex.utils.before_request"]
# after_request = ["a3_jollyflex.utils.after_request"]

# Job Events
# ----------
# before_job = ["a3_jollyflex.utils.before_job"]
# after_job = ["a3_jollyflex.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"a3_jollyflex.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

