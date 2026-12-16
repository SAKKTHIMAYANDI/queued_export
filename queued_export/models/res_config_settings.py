from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    queued_export_threshold = fields.Integer(
        "Queue above", config_parameter="queued_export.threshold", default=2000)
    queued_export_max_rows = fields.Integer(
        "Maximum records", config_parameter="queued_export.max_rows", default=100000)
    queued_export_max_open_jobs = fields.Integer(
        "Open exports per user", config_parameter="queued_export.max_open_jobs", default=3)
    queued_export_retention_days = fields.Integer(
        "Keep files (days)", config_parameter="queued_export.retention_days", default=7)
    queued_export_send_email = fields.Boolean(
        "Email when ready", config_parameter="queued_export.send_email")
