import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

export const queuedExportService = {
    dependencies: ["bus_service", "notification"],
    start(env, { bus_service, notification }) {
        bus_service.subscribe("queued_export/updated", ({ id, name, state }) => {
            env.bus.trigger("QUEUED_EXPORT:UPDATED");
            if (state === "done") {
                const close = notification.add(name, {
                    title: _t("Export ready"),
                    type: "success",
                    sticky: true,
                    buttons: [
                        {
                            name: _t("Download"),
                            primary: true,
                            onClick: () => {
                                browser.location.assign(`/queued_export/download/${id}`);
                                close();
                            },
                        },
                    ],
                });
            } else if (state === "failed") {
                notification.add(name, { title: _t("Export failed"), type: "danger" });
            }
        });
        bus_service.start();
    },
};

registry.category("services").add("queued_export", queuedExportService);
