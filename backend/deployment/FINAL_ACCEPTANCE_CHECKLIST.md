# EstateGuard Phase 1 Final Acceptance Checklist

## 1. Release integration

- [ ] Confirm final approved combined commit.
- [ ] Reconcile service-level role authorization.
- [ ] Restore populated end-to-end regression tests.
- [ ] Reconcile API contract documentation.
- [ ] Integrate deployment preparation branch.
- [ ] Confirm clean working directory.
- [ ] Complete final backend regression tests.
- [ ] Complete frontend lint and production build.

## 2. Company and property registration

- [ ] Internal manager creates a company.
- [ ] Register company contact details.
- [ ] Record contact consent.
- [ ] Register company property.
- [ ] Add property identifiers and supporting documents.
- [ ] Verify property eligibility for monitoring.

## 3. Newspaper collection

- [ ] Configure an approved newspaper source.
- [ ] Execute newspaper collection.
- [ ] Verify collection run status.
- [ ] Verify PDF download and registration.
- [ ] Verify file hash and duplicate prevention.
- [ ] Verify automatic processing dispatch.

## 4. Notice processing

- [ ] Verify PDF page extraction.
- [ ] Verify OCR processing.
- [ ] Verify notice classification.
- [ ] Verify extracted property identifiers.
- [ ] Verify original notice crop.
- [ ] Verify extraction evidence.
- [ ] Manager reviews and approves a valid notice.
- [ ] Unverified notices remain ineligible for alerts.

## 5. Property monitoring

- [ ] Configure monitoring schedule.
- [ ] Verify eligible company properties.
- [ ] Create monitoring run.
- [ ] Verify newspaper coverage.
- [ ] Verify monitoring result.
- [ ] Verify notice association evidence.
- [ ] Verify property matching.
- [ ] Verify match provenance.
- [ ] Verify pending match review.
- [ ] Verify no alert before manager confirmation.

## 6. Match review and alert generation

- [ ] Manager reviews matching evidence.
- [ ] Manager explicitly confirms a valid match.
- [ ] Verify match review history.
- [ ] Verify company alert creation.
- [ ] Reject confirmation of conflicting matches.
- [ ] Reject stale or invalid evidence.
- [ ] Prevent duplicate alert creation.
- [ ] Verify alert withdrawal after evidence invalidation.
- [ ] Verify pending delivery cancellation.

## 7. Contact and mock delivery

Run only in approved isolated staging.

- [ ] Verify consent-based recipient selection.
- [ ] Verify unconsented contacts are excluded.
- [ ] Verify WhatsApp mock delivery.
- [ ] Verify email mock delivery.
- [ ] Verify duplicate delivery prevention.
- [ ] Verify consent withdrawal cancellation.
- [ ] Verify retry scheduling.
- [ ] Verify retry exhaustion handling.
- [ ] Verify unknown outcomes are not automatically resent.
- [ ] Confirm no external messages were transmitted.

## 8. Internal access control

- [ ] Technical owner access validated.
- [ ] Manager access validated.
- [ ] Employee read-only operations validated.
- [ ] Employee cannot approve notices.
- [ ] Employee cannot confirm property matches.
- [ ] Employee cannot modify contact consent.
- [ ] Employee cannot access restricted delivery reports.
- [ ] Direct permission escalation is blocked.
- [ ] Unauthorized staff access is blocked.
- [ ] Customer access to internal APIs is blocked.
- [ ] Anonymous access to internal APIs is blocked.
- [ ] Sensitive evidence requires authorization.

## 9. Reporting and frontend integration

- [ ] Monitoring overview displays correct values.
- [ ] Monitoring runs and schedules display correctly.
- [ ] Monitoring results display correctly.
- [ ] Pending match reviews display correctly.
- [ ] Company alerts display correctly.
- [ ] Manager delivery reports display correctly.
- [ ] Reevaluation records display correctly.
- [ ] Frontend respects role restrictions.
- [ ] Session authentication and CSRF work correctly.

## 10. Production infrastructure

- [ ] Approved hosting server provisioned.
- [ ] Production environment configured securely.
- [ ] PostgreSQL connectivity validated.
- [ ] Authenticated Redis connectivity validated.
- [ ] Gunicorn service validated.
- [ ] Nginx configuration validated.
- [ ] HTTPS and forwarded headers validated.
- [ ] Secure session and CSRF cookies validated.
- [ ] Static files accessible.
- [ ] Private media inaccessible through public URLs.
- [ ] Tesseract languages validated.
- [ ] Playwright browser execution validated.
- [ ] Celery Worker connectivity validated.
- [ ] Celery queue routing validated.
- [ ] Single Beat instance validated.
- [ ] Scheduled tasks enabled only after approval.
- [ ] HSTS configured after HTTPS validation.

## 11. Backup and recovery

- [ ] Database backup created.
- [ ] Media backup created.
- [ ] Backup checksums verified.
- [ ] Disposable database restoration successful.
- [ ] Media restoration successful.
- [ ] Restored document paths verified.
- [ ] Recovery preview commands validated.
- [ ] Interrupted task recovery rehearsed.
- [ ] Rollback procedure rehearsed.

## 12. Release approval

- [ ] Populated positive demonstration completed.
- [ ] All critical defects resolved.
- [ ] Final validation results documented.
- [ ] Deployment instructions reviewed.
- [ ] Real WhatsApp delivery remains disabled.
- [ ] Real email delivery remains disabled.
- [ ] Production mock delivery remains disabled.
- [ ] Automatic recovery remains disabled.
- [ ] Joint developer approval obtained.
- [ ] Business release approval obtained.

Production release is prohibited until all applicable
critical acceptance checks are completed.
