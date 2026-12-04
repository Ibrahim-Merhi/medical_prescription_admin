# Medical Prescription Administration

Independent Frappe v16 application for the Medical Administration Control Center. The Administrator-only Desk view provides site checks, web-host health, recent ERPNext events, and HIS credential settings. The application adds no clinical fields or records, starts no background service, and makes no HIS or NAS requests.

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

Use the optional local credential provider below for both OmniSync engines.

### OmniSync Python engine and Bash fallback

The optional credential provider serves the saved Frappe fields over a Unix socket on the same host as the Frappe site. Systemd owns the socket, and the provider independently checks the connecting UID. The provider has no HTTP route. A process running under the OmniSync account can retrieve the API credentials by design, so dedicate that account to the integration.

On hospital staging, an OS administrator should:

1. Install or migrate the app. In the control center, enter credentials for the existing restricted HIS integration identity.
2. Review both unit files in `integrations/omnisync`. Set the Frappe site and bench paths and match the actual Frappe and OmniSync users. Keep `SocketUser` and `--account` aligned. Install the units under `/etc/systemd/system`, reload systemd, then enable and start `mpa-his-credentials.socket`.
3. Install `read_curl_config.py` in the OmniSync working directory. Apply `hisscript-credentials.patch` to a staging copy of the exact **redacted** Bash script supplied for this change using `patch -p1`. Rebase the patch if the live script differs. Apply `omnisync-fast-credentials.patch` to a staging copy of the supplied `omnisync_fast.py` using `patch -p1`. Rebase it if the live script differs. Apply `omnisync-cron-status.patch` to the supplied cron wrapper using `patch -p1`. Keep the existing cron schedule and shared lock. Both engines stop when the NAS is unmounted and leave mount recovery to the host administrator. Both engines expect the socket at `/run/mpa-his-credentials.sock` unless `MPA_HIS_CREDENTIAL_SOCKET` specifies another location.
4. Verify that only the OmniSync account can connect, then test the API health check and a synthetic HIS import on an isolated share in both execution modes. Both engines verify TLS certificates. Add the hospital CA to the operating system trust store if staging uses a private CA.
5. Keep the previous scripts in restricted backup storage for rollback. To roll back, restore both scripts through the established OmniSync deployment process, then disable the socket. Keep any script containing embedded credentials out of Git.

The Python engine reads its credentials when a processing pass reaches the API health check. Update both credentials together in ERPNext when rotating the token. Stage and verify both engine patches with the same provider before production deployment.

## Production readiness

The current release is a launcher, site checks, and an optional HIS credential handoff. Hospital staging must verify the live Server Script's dedicated caller authorization, POST-only imports, patient and case identity checks, and database uniqueness before enabling production writes.

On the authorized hospital console, check the following without copying secrets, production records, or complete configuration files:

- Run `hostname` and `bench version` from the actual bench. Confirm the target site, Healthcare version, and whether the app can be tested on a separate hospital staging site.
- Check the active OmniSync crontab as the OmniSync service account. Confirm its working directory, script revisions, and the account that will own the credential socket.
- Run `findmnt --mountpoint /mnt/hisshare -no TARGET,FSTYPE` or use the verified mount path. Confirm an isolated staging mount before testing imports.
- In ERPNext, confirm Allow Guest is off, review the integration user's roles, and inspect the Unique settings on the Patient medical-file field and Inpatient Record case-number field.

Verify the full integration with synthetic files in both engine modes. Include valid and invalid authentication, duplicate and concurrent cases, conflicting patient identifiers, archive behavior, NAS outages, and rollback. Pin the verified revision before deploying the independent app or changing the production integration.

### Blank HIS records

The engine patches skip blank or whitespace-only lines. A new file with no non-blank records enters the existing failure path and is not registered as a successful import. Validate on staging with LF and CRLF fixtures, Arabic text, blank rows around valid rows, and empty files before replacing either hospital engine.

## ERPNext operations and log exploration

Open **Medical Admin** from the Desk grid. **Web host** reports Linux memory utilization, the filesystem that contains the Frappe site, and the one-minute system load. System load is a load average, not a CPU utilization percentage. The measurements describe the web host; an independent OmniSync or NAS host requires separate telemetry.

**Log Explorer** searches ERPNext Error Log, Integration Request, and Transaction Deletion Record by date range and exact record ID. It displays up to 25 records per page. Error categories are based on recognized text in the source log, and serve as investigation labels rather than verified root causes. The explorer returns record references, timestamps, categories and statuses. The corresponding Frappe record is available through its Desk link to an authorized Administrator.

Complete hospital acceptance still requires verified host telemetry, OmniSync execution and registry history, an incident lifecycle, controlled manual imports and archive recovery, NAS reconciliation, clinical regression, alert and audit coverage, and a documented defensive security assessment. These operations need approved staging access and synthetic records before deployment.

### OmniSync server and cron activity

Run the collector under the existing OmniSync service account on staging. It needs read access to the four OmniSync logs and write access to a dedicated report directory. Give the Frappe service account read access only to the report directory and snapshot through the directory's group ACL. Verify the permissions before scheduling the collector.

```sh
python3 /path/to/medical_prescription_admin/medical_prescription_admin/omnisync_report.py \
    --log-directory /path/to/omnisync \
    --output /path/to/report-directory/omnisync.json
```

Set `mpa_omnisync_report_path` to the absolute snapshot path in the staging site's configuration. Schedule the collector separately from OmniSync. A 60-second collection interval is compatible with the dashboard's three-minute stale indicator. Monitor the collector's exit status through the host scheduler.

The dashboard reads only the structured snapshot. It shows recognized events from the recent tails of `last_run.txt`, `runs.log`, `cron.log`, and `run.log`. It includes timestamps, source, engine, result, exit code, duration and counters when available. It does not expose raw tracebacks, patient data, or arbitrary server files. Absence of a recognized error or a recent snapshot does not prove a cron job succeeded.

**HIS file processing report** also reads recent rows from `upload_log.csv` and `upload_edit_log.csv`. It shows the original HIS filename and the outcome reported by ERPNext. A patient edit file can create an admission, so the report displays the file type separately from the API outcome. Updated engine patches append a UTC processing time to new rows. Historical CSV rows display an unrecorded processing time. The report separately uses the newest indexed file modification time when a matching copy exists. It uses append order within each source and does not infer processing time from file modification or confirm archival. Filenames contain medical-file and case identifiers. Keep the report directory access restricted.

### HIS filename and medical-file lookup

The app can search an optional read-only SQLite index maintained by the OmniSync service account. It indexes filenames, folder labels, file sizes and modification times. It does not copy TXT contents. The dashboard separately shows current ERPNext Patient and Inpatient Record matches and recent import outcomes. A matching archived filename does not establish that the current clinical fields equal the archived revision.

Install `his_catalog.py` as a standalone host script and run it as `rootnini` with `--nas-root`, `--log-directory`, and `--output` arguments. Use the existing restricted Medical Admin report directory so the Frappe account can read the resulting index. Set the site config key `mpa_his_catalog_path` to the index's absolute path. Schedule it separately from the every-minute run report, for example every 10 minutes, after checking the initial scan time.

The scanner checks the named NAS folders and local quarantine, plus directories literally named `deleted` and `skipped`. Unknown, missing, or inaccessible directories are identified as unavailable. A missing result does not prove that a file was deleted, nor does a skipped ERPNext attempt imply that a file exists in a skipped folder. The scan does not follow directory or entry symlinks.

### Manual admission intake on staging

**Sync to server and ERPNext** queues a validated admission for the existing OmniSync engine. A queued file still needs to appear in the processing report before an import can be confirmed. Existing cases, active admissions, matching files in the intake or archive, and names in the prior processing registries require review. Patient edits and retries of prior quarantined files require a separate revision-aware recovery flow.

On isolated staging, install `his_intake.py` as `/usr/local/bin/medical-admin-his-intake.py`. Review the account names, mount, and work directory in the two intake systemd units under `integrations/omnisync`. Install and start the socket, then set the staging site's `mpa_his_intake_socket` to `/run/mpa-his-intake.sock`. The host account checks the connecting UID and acquires the same lock as OmniSync. The NAS must support atomic hard-link creation within the incoming folder; an unsupported filesystem fails the handoff. The service never overwrites an existing destination.

Run staging tests using synthetic admissions, including overlapping requests, an existing active admission, a busy lock, and archival. Check the intake service journal for the queued fingerprint and the OmniSync logs for the final outcome. Keep this socket unconfigured on production until the HIS API caller restriction and concurrency behavior have been verified.

### Reconciliation and operational checks

Open **NAS reconciliation** to compare a page of filenames in an indexed folder with current ERPNext identifiers. The report checks for missing or duplicate records, conflicting patient identities, cancelled admissions, and quarantine entries with a matching admission. It shows the index timestamp and folder scan coverage. Results are read-only and do not compare original TXT field values or establish that a revision should be replayed.

**Security Center** reports the enabled HIS API Server Script's Guest setting, site Developer Mode, and whether a manual intake socket is configured. **Operational alerts** highlights stale OmniSync snapshots, high web-host utilization, and configuration findings requiring attention. These are dashboard checks, not a penetration assessment or a scheduled notification service.

**Manual intake audit** records the filename, SHA-256 digest, submitting account, time, and handoff state. A request is recorded before the socket handoff. A timeout is marked unconfirmed and should be resolved against the service journal and intake location before retrying. The audit excludes TXT contents and credentials. It covers the manual admission handoff, rather than all hospital administrative actions.

### Retained OmniSync server history

Update the installed collector and add `--history /var/lib/medical-admin/omnisync-history.sqlite` to its existing collection command. Set `mpa_omnisync_history_path` on the site to the same path. Use the existing restricted report directory and run the collector as `rootnini`. Set `--retention-days` to 1–90 days if the default of 30 days is unsuitable. History contains deduplicated recognized events sampled from the bounded log tails. It is not a raw server log archive.

### Recovery controls on hospital staging

After migrating, update the standalone `his_intake.py` used by the intake service, including its systemd registration if this is a first install. Leave the recovery flags unset on production. On an isolated staging site, enable the recovery functions individually with `mpa_enable_archive_retry`, `mpa_enable_quarantine_retry`, and `mpa_enable_patient_edit_resync` set to `1`. The latter also requires quarantine retry. The intake socket must be configured.

- Archive-only recovery verifies the saved successful edit filename and SHA-256, then creates the missing Done copy under the shared lock. It leaves the incoming source intact and does not call the HIS ERPNext API. Existing archive copies require review.
- Admission quarantine retry requires compatible ERPNext identifiers and no prior admission or active conflict. It backs up the reviewed file, removes only matching failed-file entries, and puts the file back into the existing intake.
- Patient-edit resync handles eligible quarantined, never-successful edits with a matching open admission. It blocks conflicting state, prior successful or active revisions, and ERPNext records modified after the source file. The file modification check is a conservative screening condition, not proof of HIS revision order.
- Test target NAS hard-link behavior, service permissions, the same lock used by both engines, simultaneous SyncPack writes, restore of the quarantine backup, and the final ERPNext processing outcome. Verify the dedicated HIS API caller and its server-side identity and concurrency checks before enabling any production recovery.

### Hospital activation verification

The site configuration is necessary but does not establish that the service is working. Medical Admin now queries the local service using the restricted socket and requires its health check to see a mounted share, the existing writable shared lock, and writable intake, archive, quarantine and backup directories. Verify the separate hospital staging setup before enabling any execution options.

Run these checks on the VM that hosts the staging site, substituting the verified staging paths:

```sh
hostname
findmnt --mountpoint "$staging_nas" -no TARGET,SOURCE,FSTYPE
sudo -u rootnini test -w "$staging_omnisync/hisscript.lock"
sudo systemctl status mpa-his-intake.socket --no-pager
stat -c '%U %a %n' /run/mpa-his-intake.sock
```

As the staging Frappe user, run `bench --site "$staging_site" list-apps` and `bench doctor` from the staging bench. Confirm the application schema is migrated, Redis and the short worker are running, the socket owner matches `--account`, and the active cron wrapper and both engine modes use the staged directories and staging HIS API. Compare the mounted share's source with the production share and verify that the stage cannot use the production HIS endpoint or credentials. A DNS name or a socket claiming healthy does not verify isolation.

Install the verified `his_intake.py` and the two systemd units following the staging instructions above, then enable and start `mpa-his-intake.socket`. Use the site settings above to select the requested features. The dashboard should report that the service and its directories responded. The controls remain unavailable if the service cannot answer or lacks a required directory.

For acceptance, submit synthetic cases for a missing archive, a quarantined new admission, a quarantined admission already present in ERPNext, and an eligible and stale quarantined edit. Observe `Waiting for worker`, `Checking evidence`, and the final handoff result in Manual intake audit. A reconciled admission records its identity match without moving the file or reimporting. A queued retry still requires checking the actual OmniSync outcome. An archive success must show a new copy with the exact digest and zero clinical API requests. Verify simultaneous arrivals, credentials/TLS, permission denial, busy locking, retries after worker interruption, and clinical data freshness through the actual HIS endpoint. Edit replay must stay disabled until the HIS API can enforce the revision/record freshness check through its clinical write; a check before asynchronous queuing alone cannot eliminate intervening writes.
