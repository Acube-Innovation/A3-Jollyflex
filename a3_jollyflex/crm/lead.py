"""Lead hooks."""

import frappe

EMAIL_SOURCE = "Email"
BOUNCE_SENDERS = ("mailer-daemon", "postmaster")


def before_insert(doc, method=None):
	"""A Lead that Frappe creates from an incoming email: skip bounces, otherwise set the UTM Source to Email.

	shortcut: Frappe's mail pull inserts the Lead with mandatory checks off and sets no source, so
	that is the test; any other code inserting a source-less Lead that way is tagged Email too.
	Upgrade to an explicit flag if that ever happens.
	"""
	if doc.get("utm_source") or not doc.get("email_id") or not doc.flags.ignore_mandatory:
		return
	if is_bounce_sender(doc.email_id):
		# the mail pull catches this, links the mail to no record and creates no Lead
		raise frappe.DuplicateEntryError("Lead", doc.email_id, "bounce or spam sender")
	if frappe.db.exists("UTM Source", EMAIL_SOURCE):
		doc.utm_source = EMAIL_SOURCE


def is_bounce_sender(email_id):
	email_id = email_id.strip().lower()
	return email_id.split("@")[0] in BOUNCE_SENDERS or bool(
		frappe.db.exists("Email Rule", {"email_id": email_id, "is_spam": 1})
	)
