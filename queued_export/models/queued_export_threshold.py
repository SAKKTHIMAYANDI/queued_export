from odoo import api, fields, models


class QueuedExportThreshold(models.Model):
    _name = "queued.export.threshold"
    _description = "Queued Export Threshold per Model"
    _rec_name = "model_id"

    model_id = fields.Many2one(
	    "ir.model",
	    "Model",
	    required=True,
	    ondelete="cascade",
	    domain=[("transient", "=", False)]
	)
    model_name = fields.Char("Technical Name", related="model_id.model", store=True, index=True)
    threshold = fields.Integer(
        "Queue above", required=True, default=500,
        help="Exports with more records than this are built in the background.")

    _sql_constraints = [
        ("unique_model", "unique(model_id)", "This model already has a threshold."),
        ("positive", "check(threshold >= 0)", "The threshold cannot be negative."),
    ]
