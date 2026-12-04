from rest_framework import serializers, status
from rest_framework.response import Response

from notices.models import Notice, NoticeEntity

from notices.serializers import NoticeEntitySerializer

from notices.services.entity_correction import (
    correct_notice_entity,
    EntityCorrectionConflict,
)


class EntityCorrectionSerializer(serializers.Serializer):

    entity_id = serializers.IntegerField(min_value=1)

    expected_value = serializers.CharField(
        trim_whitespace=False,
        max_length=10000,
    )

    new_value = serializers.CharField(
        max_length=2000,
        allow_blank=False,
    )

    reason = serializers.CharField(
        max_length=5000,
        allow_blank=False,
    )


def execute_entity_correction(request, notice_id):

    serializer = EntityCorrectionSerializer(
        data=request.data
    )

    serializer.is_valid(raise_exception=True)

    try:

        entity = correct_notice_entity(
            notice_id=notice_id,
            reviewer=request.user,
            **serializer.validated_data,
        )

    except EntityCorrectionConflict as exc:

        return Response(
            {"error": str(exc)},
            status=status.HTTP_409_CONFLICT,
        )

    except (Notice.DoesNotExist, NoticeEntity.DoesNotExist):

        return Response(
            {"error": "Notice or entity not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    except ValueError as exc:

        return Response(
            {"error": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    except PermissionError as exc:

        return Response(
            {"error": str(exc)},
            status=status.HTTP_403_FORBIDDEN,
        )

    return Response(
        {
            "message": "Entity corrected successfully.",
            "notice_id": notice_id,
            "requires_property_verification": True,
            "entity": NoticeEntitySerializer(entity).data,
        },
        status=status.HTTP_200_OK,
    )
