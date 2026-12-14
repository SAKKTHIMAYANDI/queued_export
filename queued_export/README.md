# Queued Export (Odoo 19.0)

Large list exports are built in the background. The user gets a notification and
downloads the file from the icon in the top bar.

## Install

1. Copy the `queued_export` folder into your addons path.
2. Restart Odoo, update the apps list, install **Queued Export**.
3. Requires the Python package `xlsxwriter` (normally already installed with Odoo).

Scheduled actions must be running (`max_cron_threads` above 0).

## Configure

Settings > Queued Export: threshold, per-model thresholds, maximum records,
open exports per user, retention days, optional email.

## Behaviour and limits

- Applies to the **Export** dialog. The "Export All" shortcut and grouped exports
  still download immediately, as in standard Odoo.
- The list of records is fixed when the export is requested. Values are read when
  the file is built, with the requester's access rights.
- Exports are processed one at a time.
- Very large exports can exceed Odoo's cron time limit (`limit_time_real_cron`).
  The job is then marked Failed on the next run. Lower "Maximum records" or raise
  the limit.
- Owners and Settings administrators can download a file.

## Tests

Run: `odoo-bin -d <test_db> -i queued_export --test-enable --test-tags /queued_export --stop-after-init`

Before publishing, set `author` and `license` in `__manifest__.py`.


## Odoo Apps listing assets

The module includes `static/description/index.html`, `banner.png`, the module icon, and the supplied product demonstration video for the Odoo Apps listing.
