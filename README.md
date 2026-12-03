# Medical Prescription Administration

Independent Frappe v16 application for the Medical Administration Control Center. Version 0.1.0 provides an Administrator-only launcher and a read-only site check. The application adds no clinical fields or records, starts no background service, and makes no HIS or NAS requests.

## Install on an isolated development site

Use a Frappe v16 bench with ERPNext v16 and Python 3.14. Replace the example paths and site name with the development equivalents.

```sh
bench get-app /absolute/path/to/medical_prescription_admin
bench --site dev.example.test install-app medical_prescription_admin
bench build --app medical_prescription_admin
```

Sign in as the built-in Administrator and open Medical Administration Control Center from the Apps screen. Confirm the application is absent for System Manager and other users and that direct requests to `/medical-administration` are denied. After an Administrator page load, repeat the direct request signed out to verify that the response stays private through the site's reverse proxy. Keep proxy caching disabled for this route.

## Hospital integration

This version is a development foundation. The hospital staging environment and the OmniSync and HIS implementations are required to establish their real file, API, locking, revision, archive, and recovery contracts. Provide a sanitized copy of the active Python engine, Bash fallback, cron wrapper, registry formats, HIS Server Script, and mappings. Use synthetic patient records and a staging NAS or equivalent isolated share for integration acceptance. Avoid checking in credentials, real HIS files, hospital backups, or unredacted logs.

Use a separate least-privilege machine identity for future telemetry. Implement any approved recovery against the verified OmniSync lock and supported entry point. Test duplicates, conflicting revisions and admissions, retries, and archival failures before enabling a clinical write. Release and install an approved Git tag only after staging validation.

## HIS API credentials

As the built-in Administrator, open **Manage HIS integration credentials** from the control center. Both fields use Frappe Password storage. Keep the site encryption key in the site's protected backup process, separate from routine diagnostic exports.

These fields prepare for the verified HIS integration. The current app does not use or transmit their values. Wire credential consumption after confirming where the existing script executes and how its service identity is provisioned.
