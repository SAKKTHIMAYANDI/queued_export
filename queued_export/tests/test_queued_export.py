import io
import zipfile
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged


class QueuedExportCommon:

    @classmethod
    def _setup_data(cls):
        cls.user = new_test_user(
            cls.env, "exporter", groups="base.group_user,base.group_allow_export,base.group_partner_manager")
        cls.other = new_test_user(
            cls.env, "other", groups="base.group_user,base.group_allow_export")
        cls.partners = cls.env["res.partner"].create(
            [{"name": "QE %02d" % i} for i in range(12)] + [{"name": "=1+1 QE"}])
        cls.env["ir.config_parameter"].sudo().set_int("queued_export.threshold", 5)
        cls.Job = cls.env["queued.export.job"]

    def _params(self, **kwargs):
        return {
            "model": "res.partner",
            "format": "csv",
            "fields": [{"name": "name", "label": "Name"}],
            "import_compat": False,
            "domain": [("id", "in", self.partners.ids)],
            "ids": False,
            "context": {"lang": "en_US"},
            **kwargs,
        }

    def _queue(self, user=None, **kwargs):
        result = self.Job.with_user(user or self.user).enqueue(self._params(**kwargs))
        self.assertTrue(result["queued"])
        return self.Job.browse(result["id"])


@tagged("post_install", "-at_install")
class TestQueuedExport(QueuedExportCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_data()

    def test_small_export_is_not_queued(self):
        result = self.Job.with_user(self.user).enqueue(self._params(ids=self.partners.ids[:5]))
        self.assertEqual(result, {"queued": False})

    def test_per_model_threshold(self):
        self.env["queued.export.threshold"].create({
            "model_id": self.env["ir.model"]._get("res.partner").id, "threshold": 100})
        result = self.Job.with_user(self.user).enqueue(self._params())
        self.assertFalse(result["queued"])

    def test_csv_content_and_formula_protection(self):
        job = self._queue()
        job._run()
        self.assertEqual(job.state, "done", job.error)
        self.assertEqual(job.row_count, 13)
        lines = job.attachment_id.raw.decode().splitlines()
        self.assertEqual(lines[0], '"Name"')
        self.assertIn('"\'=1+1 QE"', lines)

    def test_xlsx_content(self):
        job = self._queue(format="xlsx")
        job._run()
        self.assertEqual(job.state, "done", job.error)
        with zipfile.ZipFile(io.BytesIO(job.attachment_id.raw)) as archive:
            sheet = archive.read("xl/worksheets/sheet1.xml").decode()
        self.assertIn("=1+1 QE", sheet)
        self.assertNotIn("<f>", sheet, "record text must not become a formula")

    def test_import_compatible_export(self):
        job = self._queue(import_compat=True, fields=[{"name": "id"}, {"name": "name"}])
        job._run()
        self.assertEqual(job.state, "done", job.error)
        self.assertEqual(job.attachment_id.raw.decode().splitlines()[0], '"id","name"')

    def test_record_rules_apply_in_background(self):
        job = self._queue()
        self.env["ir.access"].create({
            "name": "hide one", "model_id": self.env["ir.model"]._get("res.partner").id,
            "operation": "r",
            "domain": "[('id', '!=', %s)]" % self.partners[0].id,
        })
        job._run()
        self.assertEqual(job.state, "failed")
        self.assertFalse(job.attachment_id)

    def test_export_right_revoked(self):
        job = self._queue()
        self.user.group_ids = [Command.unlink(self.env.ref("base.group_allow_export").id)]
        job._run()
        self.assertEqual(job.state, "failed")
        with self.assertRaises(AccessError):
            self.Job.with_user(self.user).enqueue(self._params())

    def test_limits(self):
        config = self.env["ir.config_parameter"].sudo()
        config.set_int("queued_export.max_rows", 10)
        with self.assertRaises(UserError):
            self._queue()
        config.set_int("queued_export.max_rows", 100)
        config.set_int("queued_export.max_open_jobs", 1)
        self._queue()
        with self.assertRaises(UserError):
            self._queue()

    def test_privacy(self):
        job = self._queue()
        job._run()
        other_job = job.with_user(self.other)
        with self.assertRaises(AccessError):
            other_job.read(["name"])
        with self.assertRaises(AccessError):
            other_job.action_retry()
        with self.assertRaises(AccessError):
            job.attachment_id.with_user(self.other).read(["raw"])
        with self.assertRaises(AccessError):
            self.Job.with_user(self.user).create({"name": "x"})
        with self.assertRaises(AccessError):
            job.with_user(self.user).write({"user_id": self.other.id})

    def test_retry_and_cleanup(self):
        job = self._queue()
        job._set_failed("boom")
        job.with_user(self.user).action_retry()
        self.assertEqual(job.state, "pending")
        job._run()
        attachment = job.attachment_id
        job.date_done = fields.Datetime.now() - timedelta(days=30)
        self.Job._gc_old_jobs()
        self.assertFalse(job.exists())
        self.assertFalse(attachment.exists())

    def test_cron_processes_queue_and_recovers_stale_jobs(self):
        self.env["ir.config_parameter"].sudo().set_bool("queued_export.send_email", True)
        stale = self._queue()
        stale.state = "running"
        job = self._queue()
        with self.enter_registry_test_mode():
            self.env.ref("queued_export.ir_cron_queued_export").method_direct_trigger()
        self.env.invalidate_all()
        self.assertEqual(stale.state, "failed")
        self.assertEqual(job.state, "done", job.error)
        self.assertTrue(self.env["mail.mail"].search([("subject", "ilike", job.name)]))


@tagged("post_install", "-at_install")
class TestQueuedExportDownload(QueuedExportCommon, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_data()

    def test_download_owner_only(self):
        job = self._queue()
        job._run()
        url = "/queued_export/download/%s" % job.id
        self.authenticate("other", "other")
        self.assertEqual(self.url_open(url).status_code, 403)
        self.authenticate("exporter", "exporter")
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertIn("QE 01", response.text)
