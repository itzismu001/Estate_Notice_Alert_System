from rest_framework.response import Response

from notices.models import NoticeExtractionEvidence

from notices.serializers import NoticeEntitySerializer

from notices.evidence_serializers import (
    NoticeExtractionEvidenceSerializer,
)


def retrieve_notice_entities(notice):

    entities = notice.entities.all()

    serializer = NoticeEntitySerializer(
        entities,
        many=True,
    )

    return Response({
        "notice_id": notice.id,
        "notice_status": notice.status,
        "count": len(serializer.data),
        "requires_property_verification": True,
        "entities": serializer.data,
    })


def retrieve_notice_evidence(notice):

    evidence = (
        NoticeExtractionEvidence.objects
        .filter(notice_page__notice=notice)
        .select_related(
            "notice_page__document_page"
        )
        .order_by(
            "notice_page__page_sequence",
            "id",
        )
    )

    serializer = NoticeExtractionEvidenceSerializer(
        evidence,
        many=True,
    )

    return Response({
        "notice_id": notice.id,
        "notice_status": notice.status,
        "count": len(serializer.data),
        "requires_property_verification": True,
        "evidence": serializer.data,
    })
