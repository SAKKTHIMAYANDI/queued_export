{
    "name": "Queued Export",
    "version": "18.0.1.0.0",
    "summary": "Run large list exports in the background and download them when ready",
    "category": "Productivity",
    "author": "USA Software Technologies",
    "license": "LGPL-3",
    "depends": ["base_setup", "web", "mail"],
    "external_dependencies": {"python": ["xlsxwriter"]},
    "data": [
        "security/ir.model.access.csv",
        "security/security.xml",
        "data/ir_cron.xml",
        "views/queued_export_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "assets": {
        "web.assets_backend": ["queued_export/static/src/**/*"],
    },
    "images": ['static/description/banner.png'],
    "installable": True,
    "application": False,
}
