{
    "name": "Queued Export",
    "version": "20.0.1.0.0",
    "summary": "Run large list exports in the background and download them when ready",
    "category": "Productivity",
    "author": "Your Company",
    "license": "LGPL-3",
    "depends": ["base_setup", "web", "mail"],
    "external_dependencies": {"python": ["xlsxwriter"]},
    "data": [
        "security/ir.access.csv",
        "data/ir_cron.xml",
        "views/queued_export_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "assets": {
        "web.assets_backend": ["queued_export/static/src/**/*"],
    },
}
