from odoo import http
from odoo.http import request


class QueuedExportController(http.Controller):

    @http.route("/queued_export/download/<int:job_id>", type="http", auth="user")
    def download(self, job_id):
        job = request.env["queued.export.job"].browse(job_id).exists()
        if not job:
            raise request.not_found()
        job.check_access("read")  # owner or administrator, see record rules
        attachment = job.sudo().attachment_id
        if job.state != "done" or not attachment:
            raise request.not_found()
        if job.user_id == request.env.user:
            job.sudo().downloaded = True
        stream = request.env["ir.binary"]._get_stream_from(
            attachment, "raw", filename=attachment.name, mimetype=attachment.mimetype)
        return stream.get_response(as_attachment=True)
