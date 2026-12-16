import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useBus, useService } from "@web/core/utils/hooks";

export class QueuedExportTray extends Component {
    static template = "queued_export.Tray";
    static components = { Dropdown };
    props = useProps({});

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dropdown = useDropdownState();
        this.state = proxy({ jobs: [] });
        useBus(this.env.bus, "QUEUED_EXPORT:UPDATED", () => this.load());
        onWillStart(() => this.load());
    }

    get readyCount() {
        return this.state.jobs.filter((job) => job.state === "done" && !job.downloaded).length;
    }

    get isBusy() {
        return this.state.jobs.some((job) => ["pending", "running"].includes(job.state));
    }

    async load() {
        this.state.jobs = await this.orm.silent.call("queued.export.job", "get_tray_data", []);
    }

    download(job) {
        browser.location.assign(`/queued_export/download/${job.id}`);
        job.downloaded = true;
    }

    async retry(job) {
        await this.orm.call("queued.export.job", "action_retry", [[job.id]]);
        await this.load();
    }

    async remove(job) {
        await this.orm.unlink("queued.export.job", [job.id]);
        await this.load();
    }

    viewAll() {
        this.dropdown.close();
        this.action.doAction("queued_export.action_queued_export_job");
    }
}

registry.category("systray").add(
    "queued_export.tray",
    { Component: QueuedExportTray, isDisplayed: () => user.isInternalUser },
    { sequence: 30 }
);
