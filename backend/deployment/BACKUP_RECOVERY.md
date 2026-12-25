# EstateGuard Backup and Recovery

## Backup policy

Back up:

- PostgreSQL application database.
- Newspaper PDFs and private media.
- Notice crops and evidence artifacts.
- Approved deployment configuration.
- Release commit and dependency versions.

Store configuration secrets separately in protected storage.

Redis is not the authoritative application database.
Pending Redis tasks require separate operational review.

## Proposed backup frequency

- Daily database and media backups.
- Before every migration or application release.
- Before recovery operations that modify persisted data.

Proposed retention:

- Daily backups: 7 days.
- Weekly backups: 4 weeks.
- Monthly backups: 3 months.

Retention requires business approval.

Keep encrypted off-site copies.
Restrict access to authorized administrators.

## Consistent backup procedure

1. Enter an approved maintenance window.
2. Stop Beat.
3. Block new web requests and other task publishers.
4. Allow active worker tasks to finish.
5. Stop workers and web services.
6. Confirm no remaining database or media writers.
7. Configure PostgreSQL connection variables.
8. Supply credentials through a protected PGPASSFILE.
9. Execute the backup script.
10. Verify checksums and archive readability.
11. Resume approved services.

Command:

    deployment/scripts/backup.sh --maintenance-confirmed

Verification:

    deployment/scripts/verify_backup.sh /path/to/backup

Never include database passwords in shell command arguments.

## Restore rehearsal

Restore only into an isolated disposable environment first.

1. Verify backup integrity.
2. Create a new empty PostgreSQL database.
3. Configure the isolated database connection.
4. Restore the database archive.
5. Extract trusted media archives into a new private directory.
6. Verify file ownership and stored document paths.
7. Run Django checks and inspect migration status.
8. Compare database counts and sample evidence files.
9. Validate company, property, notice and alert records.
10. Keep external notifications and scheduled tasks disabled.

Example database restore:

    pg_restore --exit-on-error --no-owner --no-privileges \
        --dbname=estateguard_restore_validation database.dump

Example media restoration into an empty private directory:

    tar -xzf media.tar.gz -C /approved/isolated/media

The restore database must already exist.

Never use --clean against a live application database.

## Interrupted task recovery

Inspect:

- Collection dispatches.
- Interrupted document processing.
- Abandoned collection runs.
- Abandoned processing jobs.
- Submitted dispatches.
- Notification delivery state.
- Company delivery state.
- Monitoring reevaluation jobs.

Run recovery_preview.sh with approved deployment settings.

Review every recovery result before applying changes.

Unknown notification submission outcomes must not be
automatically resent.

Do not flush Redis or replay old queued tasks blindly.

## Release rollback

1. Stop Beat and prevent new task submissions.
2. Gracefully stop workers and web services.
3. Record the failing release commit and incident details.
4. Verify available database and media backups.
5. Restore the previous approved application release.
6. Confirm database schema compatibility.
7. Restore database and media together if required and approved.
8. Reconcile pending tasks and delivery states.
9. Validate application health and access controls.
10. Resume services only after administrator approval.

Database restoration can discard newer business records.
Obtain explicit approval before any destructive restoration.

## Release requirements

- Successful backup creation.
- Successful checksum verification.
- Successful disposable database and media restoration.
- Verified recovery procedures.
- Approved rollback plan.

These procedures are prepared but not yet runtime-validated.
