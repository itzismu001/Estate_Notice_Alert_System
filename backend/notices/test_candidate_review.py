"""Candidate selection persistence and API permissions (synthetic evidence)."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from companies.association_api import READ, ScheduleAssociationView
from documents.models import DocumentPage, SourceDocument
from notices.models import Notice, NoticeEntity, NoticeExtractionEvidence, NoticePage, ReviewHistory
from notices.services.candidate_review import (
    CANDIDATE_PERMISSIONS, CandidateReviewConflict,
    candidate_review_snapshot, save_candidate_selection,
)
from notices.services.evidence_persistence import calculate_payload_hash
from sources.models import Source
from test_files.regression_tests.test_candidate_options import NUMBERS, result_for


class CandidateReviewTests(TestCase):
    def setUp(self):
        self.manager = get_user_model().objects.create_user(username="candidate-manager", is_staff=True)
        group, _ = Group.objects.get_or_create(name="EstateGuard Managers")
        for label in set(CANDIDATE_PERMISSIONS + READ):
            app, codename = label.split(".")
            group.permissions.add(Permission.objects.get(content_type__app_label=app, codename=codename))
        self.manager.groups.add(group)
        self.employee = get_user_model().objects.create_user(username="candidate-employee", is_staff=True)
        self.employee.groups.add(Group.objects.get_or_create(name="EstateGuard Employees")[0])
        source = Source.objects.create(name="Synthetic candidate review", source_type="NEWSPAPER")
        doc = SourceDocument.objects.create(source=source, title="Synthetic", status="COMPLETED")
        self.document_page = DocumentPage.objects.create(document=doc, page_number=1)

    def make_notice(self, kind):
        result = result_for(kind)
        notice = Notice.objects.create(notice_text=result["raw_text"])
        page = NoticePage.objects.create(notice=notice, document_page=self.document_page)
        payload = {
            "notice_result": result, "verified": False, "requires_review": True,
            "approved_for_search": False, "eligible_for_alert": False,
        }
        evidence = NoticeExtractionEvidence.objects.create(
            notice_page=page, decision="ACCEPT", pipeline_version="test",
            payload=payload, payload_hash=calculate_payload_hash(payload),
        )
        return notice, evidence

    def snapshot(self, notice):
        return candidate_review_snapshot(notice_id=notice.pk, reviewer=self.manager)

    def save(self, notice, digest, choices, **kwargs):
        return save_candidate_selection(
            notice_id=notice.pk, reviewer=kwargs.get("reviewer", self.manager),
            expected_digest=digest, selections=choices,
            reason=kwargs.get("reason", "Compared against synthetic original."),
            confirm=kwargs.get("confirm", True),
        )

    def test_group_persistence_and_stale_submission(self):
        notice, evidence = self.make_notice("survey")
        digest = self.snapshot(notice)["digest"]
        self.save(notice, digest, [{"candidate_key": "survey:22"}])
        with self.assertRaises(CandidateReviewConflict):
            self.save(notice, digest, [{"candidate_key": "survey:23"}])
        remaining = self.snapshot(notice)
        self.save(notice, remaining["digest"], [
            {"candidate_key": row["key"]} for row in remaining["candidates"]
        ])
        self.assertCountEqual(notice.entities.values_list("value", flat=True), NUMBERS)
        self.assertEqual(set(notice.entities.values_list("confidence", flat=True)), {"LOW"})
        notice.refresh_from_db()
        evidence.refresh_from_db()
        self.assertEqual(notice.status, "NEEDS_REVIEW")
        self.assertFalse(evidence.payload["eligible_for_alert"])
        self.assertFalse(self.snapshot(notice)["can_edit"])
        history = ReviewHistory.objects.filter(notice=notice).latest("pk")
        self.assertEqual(history.reviewed_by_id, self.manager.pk)
        self.assertFalse(history.changes["eligible_for_alert"])

    def test_site_correction_requires_selection_and_preserves_original(self):
        notice, evidence = self.make_notice("site")
        entity = NoticeEntity.objects.create(
            notice=notice, entity_type="PROPERTY_NUMBER", value="Flat No. 0-2",
            source_text="Original party address evidence.", confidence="LOW",
        )
        digest = self.snapshot(notice)["digest"]
        with self.assertRaises(ValidationError):
            self.save(notice, digest, [{"candidate_key": "site:512"}])
        self.save(notice, digest, [{"candidate_key": "site:512", "replace_entity_id": entity.pk}])
        entity.refresh_from_db()
        self.assertEqual(entity.value, "Site No. 512")
        self.assertEqual(entity.source_text, "Original party address evidence.")
        self.assertEqual(entity.confidence, "LOW")
        self.assertEqual(notice.entities.count(), 1)
        history = ReviewHistory.objects.filter(notice=notice).latest("pk")
        self.assertEqual(history.changes["candidates"][0]["evidence_id"], evidence.pk)

    def test_unoffered_candidate_rejects_whole_batch(self):
        notice, _ = self.make_notice("survey")
        with self.assertRaises(ValidationError):
            self.save(notice, self.snapshot(notice)["digest"], [
                {"candidate_key": "survey:22"}, {"candidate_key": "survey:999"},
            ])
        self.assertFalse(notice.entities.exists())

    def test_acknowledgement_and_role_required(self):
        notice, _ = self.make_notice("survey")
        digest = self.snapshot(notice)["digest"]
        with self.assertRaises(ValidationError):
            self.save(notice, digest, [{"candidate_key": "survey:22"}], confirm=False)
        with self.assertRaises(PermissionDenied):
            self.save(notice, digest, [{"candidate_key": "survey:22"}], reviewer=self.employee)
        self.assertFalse(notice.entities.exists())

    def test_approved_notice_and_tampered_evidence_blocked(self):
        notice, evidence = self.make_notice("survey")
        digest = self.snapshot(notice)["digest"]
        evidence.payload_hash = "0" * 64
        evidence.save(update_fields=["payload_hash"])
        self.assertFalse(self.snapshot(notice)["can_edit"])
        notice.status = "APPROVED"
        notice.save(update_fields=["status"])
        with self.assertRaises(CandidateReviewConflict):
            self.save(notice, digest, [{"candidate_key": "survey:22"}])

    def test_api_write_permission_and_success(self):
        notice, _ = self.make_notice("survey")
        data = {
            "expected_digest": self.snapshot(notice)["digest"],
            "selections": [{"candidate_key": "survey:22"}],
            "reason": "Synthetic evidence reviewed.", "confirm": True,
        }
        factory = APIRequestFactory()
        view = ScheduleAssociationView.as_view()
        request = factory.patch("/", data, format="json")
        force_authenticate(request, user=self.employee)
        self.assertEqual(view(request, pk=notice.pk).status_code, 403)
        request = factory.patch("/", data, format="json")
        force_authenticate(request, user=self.manager)
        self.assertEqual(view(request, pk=notice.pk).status_code, 200)
        self.assertEqual(notice.entities.count(), 1)
