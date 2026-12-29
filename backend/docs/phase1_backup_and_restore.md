# EstateGuard Phase 1 Backup and Restoration

## Implementation

- PostgreSQL custom-format database backup.
- Media archive backup.
- SHA256 integrity verification.
- Isolated database and media restoration.
- Separate Django restoration settings.
- AES256 backup encryption and decryption verification.
- Monitoring execution coverage protection.

## Validation results

- PostgreSQL version: 18.6
- Database tables compared: 66
- Database rows compared: 534
- Media files verified: 4
- Django restored model queries: Passed
- Django migration checks: Passed
- Database and media checksums: Passed
- AES256 encryption: Passed
- Encrypted archive verification: Passed
- Combined regression: 71/71 passed
- Original database configuration preserved.

## Backup procedure

1. Stop application writers, workers and Beat.
2. Verify monitoring queues are empty.
3. Activate the isolated monitoring environment.
4. Run:

   PYTHONPATH="$PWD" python scripts/phase1_backup_restore.py

5. Verify SHA256 checksums.
6. Validate using config.settings_phase1_restore.
7. Encrypt the backup with GPG AES256.
8. Verify decryption and original archive checksums.
9. Store an approved encrypted copy off-device.

## Monitoring safety

Direct Celery execution now uses the monitoring pipeline.
Incomplete newspaper coverage blocks matching execution.
Automatic alert authorization remains disabled.

## Operational restrictions

- Never restore over the active database.
- Never commit backups, media files or credentials.
- Store backup passphrases separately.
- Never start workers using restoration settings.
- Keep external delivery and Beat disabled until approved.
- Enable HSTS only after HTTPS verification.

## Remaining production requirements

- Off-device disaster recovery verification.
- Backup retention and scheduling policy.
- Encryption key management.
- Application media-reference validation.
- Production infrastructure verification.

Local plaintext backups and the isolated restoration database
remain present and require an approved retention policy.

Row-count comparison does not establish complete database
content equivalence.
