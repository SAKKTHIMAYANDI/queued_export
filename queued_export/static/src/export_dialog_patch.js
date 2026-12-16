import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { ExportDataDialog } from "@web/views/view_dialogs/export_data_dialog";

patch(ExportDataDialog.prototype, {
    setup() {
        super.setup();
        this.queuedExportNotification = useService("notification");
    },

    async onClickExportButton() {
        const root = this.props.root;
        const importCompat = this.state.isCompatible;
        // Grouped exports keep Odoo's standard immediate download
        if (!this.state.exportList.length || (!importCompat && root.groupBy.length)) {
            return super.onClickExportButton();
        }
        const fields = this.state.exportList.map((field) => ({
            name: field.name || field.id,
            label: field.label || field.string,
            type: field.field_type || field.type,
        }));
        if (importCompat) {
            fields.unshift({ name: "id", label: _t("External ID") });
        }
        const selected = !root.isDomainSelected && root.selection.length > 0;
        this.state.disabled = true;
        let result;
        try {
            result = await this.orm.call("queued.export.job", "enqueue", [
                {
                    model: root.resModel,
                    format: this.availableFormats[this.state.selectedFormat].tag,
                    fields,
                    import_compat: importCompat,
                    domain: root.domain,
                    ids: selected ? root.selection.map((record) => record.resId) : false,
                    context: root.context,
                },
            ]);
        } finally {
            this.state.disabled = false;
        }
        if (!result.queued) {
            return super.onClickExportButton();
        }
        this.queuedExportNotification.add(
            _t("Your file is being prepared. You will be notified when it is ready."),
            { title: _t("Export queued"), type: "info" }
        );
        this.env.bus.trigger("QUEUED_EXPORT:UPDATED");
        this.props.close();
    },
});
