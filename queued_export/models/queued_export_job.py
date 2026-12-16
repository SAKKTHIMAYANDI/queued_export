import logging
import os
import tempfile
from datetime import timedelta

from markupsafe import Markup

from odoo.modules import module

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.misc import split_every
from odoo.tools.osutil import clean_filename

from .writers import WRITERS

_logger = logging.getLogger(__name__)

BATCH_SIZE = 500
DEFAULTS = {
    "queued_export.threshold": 2000,
    "queued_export.max_rows": 100000,
    "queued_export.max_open_jobs": 3,
    "queued_export.retention_days": 7,
}


class QueuedExportJob(models.Model):
    _name = "queued.export.job"
    _description = "Queued Export"
    _order = "id desc"

    name = fields.Char(required=True, readonly=True)
    user_id = fields.Many2one("res.users", "Requested by", required=True, readonly=True,
                              index=True, ondelete="cascade")
    res_model = fields.Char("Model", required=True, readonly=True)
    file_format = fields.Selection([("xlsx", "XLSX"), ("csv", "CSV")], "Format",
                                   required=True, readonly=True)
    state = fields.Selection([
        ("pending", "Waiting"),
        ("running", "Working"),
        ("done", "Ready"),
        ("failed", "Failed"),
    ], default="pending", required=True, readonly=True, index=True)
    params = fields.Json(readonly=True)
    record_count = fields.Integer("Records", readonly=True)
    row_count = fields.Integer("Rows", readonly=True)
    attachment_id = fields.Many2one("ir.attachment", "File", readonly=True, ondelete="set null")
    error = fields.Text(readonly=True)
    date_done = fields.Datetime("Finished", readonly=True)
    downloaded = fields.Boolean(readonly=True)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    @api.model
    def _get_limit(self, key):
        value = self.env["ir.config_parameter"].sudo().get_param(key)
        try:
            return int(value) if int(value) > 0 else DEFAULTS[key]
        except (TypeError, ValueError):
            return DEFAULTS[key]

    @api.model
    def _get_threshold(self, model_name):
        rule = self.env["queued.export.threshold"].sudo().search(
            [("model_name", "=", model_name)], limit=1)
        return rule.threshold if rule else self._get_limit("queued_export.threshold")

    # ------------------------------------------------------------------
    # Public API (called by the web client)
    # ------------------------------------------------------------------

    @api.model
    def enqueue(self, params):
        """Queue an export if it is large enough.

        Returns ``{"queued": False}`` for small exports, which the web client
        then downloads the standard way.
        """
        user = self.env.user
        if not (user._is_internal() and user.has_group("base.group_allow_export")):
            raise AccessError(self.env._("You are not allowed to export data."))
        model_name = params.get("model")
        file_format = params.get("format")
        export_fields = params.get("fields")
        if model_name not in self.env or file_format not in WRITERS or not export_fields:
            raise UserError(self.env._("Invalid export request."))

        context = dict(params.get("context") or {})
        Model = self.env[model_name].with_context(context)
        if Model._abstract or Model._transient:
            raise UserError(self.env._("This model cannot be exported in the background."))
        Model.check_access("read")

        ids = params.get("ids")
        domain = params.get("domain") or []
        count = len(ids) if ids else Model.search_count(domain)
        if count <= self._get_threshold(model_name):
            return {"queued": False}

        max_rows = self._get_limit("queued_export.max_rows")
        if count > max_rows:
            raise UserError(self.env._(
                "This export has %(count)s records. The limit is %(limit)s. "
                "Please narrow your selection.", count=count, limit=max_rows))
        max_open = self._get_limit("queued_export.max_open_jobs")
        open_jobs = self.sudo().search_count(
            [("user_id", "=", user.id), ("state", "in", ("pending", "running"))])
        if open_jobs >= max_open:
            raise UserError(self.env._(
                "You already have %s exports in progress. Please wait for one to finish.",
                open_jobs))

        # Freeze the selection now, so the file matches what the user saw
        if ids:
            Model.browse(ids).check_access("read")
        else:
            ids = Model.search(domain).ids

        import_compat = bool(params.get("import_compat"))
        if not Model._is_an_ordinary_table():
            export_fields = [f for f in export_fields if f["name"] != "id"]
        label = self.env["ir.model"].sudo()._get(model_name).name
        job = self.sudo().create({
            "name": "%s %s" % (label, fields.Datetime.context_timestamp(
                self, fields.Datetime.now()).strftime("%Y-%m-%d %H:%M")),
            "user_id": user.id,
            "res_model": model_name,
            "file_format": file_format,
            "record_count": len(ids),
            "params": {
                "ids": ids,
                "context": context,
                "import_compat": import_compat,
                "fields": [
                    {"name": f["name"], "label": f.get("label") or f["name"],
                     "type": f.get("type")}
                    for f in export_fields
                ],
            },
        })
        self._trigger_cron()
        return {"queued": True, "id": job.id, "name": job.name}

    @api.model
    def get_tray_data(self):
        jobs = self.search([("user_id", "=", self.env.uid)], limit=8)
        return [{
            "id": job.id,
            "name": job.name,
            "state": job.state,
            "format": job.file_format.upper(),
            "records": job.record_count,
            "error": job.error,
            "downloaded": job.downloaded,
        } for job in jobs]

    def action_retry(self):
        self.check_access("read")
        for job in self.sudo().filtered(lambda j: j.state == "failed"):
            job.write({"state": "pending", "error": False, "date_done": False})
        self._trigger_cron()
        return True

    def action_download(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": "/queued_export/download/%s" % self.id,
            "target": "download",
        }

    @api.ondelete(at_uninstall=False)
    def _unlink_except_running(self):
        if any(job.state == "running" for job in self):
            raise UserError(self.env._("An export being processed cannot be deleted."))

    # ------------------------------------------------------------------
    # Processing
    # ------------------------------------------------------------------

    @api.model
    def _trigger_cron(self):
        self.env.ref("queued_export.ir_cron_queued_export").sudo()._trigger()

    @api.model
    def _cron_process(self):
        # Odoo never runs the same scheduled action twice at once, so a job
        # still "running" here was killed (time or memory limit, restart).
        self.search([("state", "=", "running")])._set_failed(self.env._(
            "The server stopped before the export finished. "
            "Try fewer records or fields."))
        self._commit()
        while job := self.search([("state", "=", "pending")], order="id", limit=1):
            job.state = "running"
            job._notify()
            self._commit()
            job._run()
            self._commit()

    def _commit(self):
        # Each job is committed on its own so progress survives a crash.
        # Test cursors cannot commit.
        if not (self.env.registry.in_test_mode() or getattr(module, "current_test", None)):
            self.env.cr.commit()

    def _run(self):
        """Build the file of one job, as the user who requested it."""
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                self._generate_file()
        except (UserError, AccessError) as error:
            self.env.invalidate_all()
            self._set_failed(str(error))
        except Exception:
            _logger.exception("Queued export %s failed", self.id)
            self.env.invalidate_all()
            self._set_failed(self.env._("Unexpected error. An administrator can check the server log."))
        else:
            self._notify()
            self._send_email()

    def _generate_file(self):
        self.ensure_one()
        user = self.user_id
        if not (user.active and user.has_group("base.group_allow_export")):
            raise AccessError(self.env._("The requester is no longer allowed to export data."))
        params = self.params
        import_compat = params["import_compat"]
        # Never sudo here: access rights and record rules must apply
        env = self.env(
            user=user.id, su=False,
            context=dict(params["context"], import_compat=import_compat),
        )
        export_fields = params["fields"]
        names = [f["name"] for f in export_fields]
        headers = names if import_compat else [f["label"].strip() for f in export_fields]
        for field in export_fields:
            model_field = env[self.res_model]._fields.get(field["name"])
            if not field["type"] and model_field:
                field["type"] = model_field.type
        file_format = self.file_format
        model_name = self.res_model

        handle, path = tempfile.mkstemp(suffix="." + file_format)
        os.close(handle)
        try:
            writer = WRITERS[file_format](env, path, headers, export_fields)
            try:
                for batch in split_every(BATCH_SIZE, params["ids"], env[model_name].browse):
                    for row in batch.exists().export_data(names)["datas"]:
                        writer.add_row(row)
                    env.invalidate_all()
            except ValueError as error:
                if str(error) != "xlsx_row_limit":
                    raise
                raise UserError(env._("Too many rows for XLSX. Please use CSV.")) from None
            finally:
                writer.close()
            with open(path, "rb") as stream:
                content = stream.read()
        finally:
            os.unlink(path)

        attachment = self.env["ir.attachment"].sudo().create({
            "name": clean_filename("%s.%s" % (self.name, file_format)),
            "raw": content,
            "mimetype": writer.mimetype.split(";")[0],
            "res_model": self._name,
            "res_id": self.id,
        })
        self.sudo().write({
            "state": "done",
            "attachment_id": attachment.id,
            "row_count": writer.row_count,
            "date_done": fields.Datetime.now(),
            "downloaded": False,
            "error": False,
        })

    def _set_failed(self, message):
        for job in self:
            job.sudo().write({"state": "failed", "error": message,
                              "date_done": fields.Datetime.now()})
            job._notify()

    def _notify(self):
        for job in self:
            job.user_id._bus_send("queued_export/updated", {
                "id": job.id, "name": job.name, "state": job.state,
            })

    def _send_email(self):
        self.ensure_one()
        enabled = self.env["ir.config_parameter"].sudo().get_param("queued_export.send_email")
        if not enabled or not self.user_id.email:
            return
        env = self.with_context(lang=self.user_id.lang).env
        url = "%s/queued_export/download/%s" % (self.get_base_url(), self.id)
        body = Markup('<p>%s</p><p><a href="%s">%s</a></p>') % (
            env._("Your export %s is ready.", self.name), url, env._("Download"))
        self.env["mail.mail"].sudo().create({
            "subject": env._("Export ready: %s", self.name),
            "email_to": self.user_id.email_formatted,
            "body_html": body,
            "auto_delete": True,
        })
        self.env.ref("mail.ir_cron_mail_scheduler_action").sudo()._trigger()

    @api.autovacuum
    def _gc_old_jobs(self):
        limit = fields.Datetime.now() - timedelta(
            days=self._get_limit("queued_export.retention_days"))
        # deleting a job also deletes its attached file
        self.sudo().search(
            [("state", "in", ("done", "failed")), ("date_done", "<", limit)]).unlink()
