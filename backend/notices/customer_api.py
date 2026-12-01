from rest_framework.authentication import SessionAuthentication

from notices.customer_permissions import IsActiveCustomer

from notices.api_throttles import (
    CustomerSearchThrottle,
    CustomerDetailThrottle,
)

"""Authenticated customer notice endpoints."""

from django.core.paginator import Paginator, EmptyPage

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from notices.customer_serializers import (
    CustomerNoticeSerializer,
    PROPERTY_DISCLAIMER,
)

from notices.customer_search_serializers import (
    CustomerPropertySearchSerializer,
)

from notices.services.customer_notice_access import (
    customer_notice_queryset,
    get_customer_notice,
)

from notices.services.property_search import (
    SearchCriterion,
    search_notices,
)


class CustomerNoticeSearchView(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsActiveCustomer]
    throttle_classes = [CustomerSearchThrottle]



    def post(self, request):

        queryset = customer_notice_queryset(
            request.user
        )

        serializer = CustomerPropertySearchSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        data = serializer.validated_data

        criteria = [
            SearchCriterion(**criterion)
            for criterion in data["criteria"]
        ]

        matches = search_notices(
            criteria,
            match_mode=data["match_mode"],
            notice_type=data.get("notice_type"),
        )

        notice_ids = list(dict.fromkeys(
            match["notice_id"]
            for match in matches
        ))

        # Revalidate approved status before pagination.

        approved_ids = set(
            queryset.filter(
                pk__in=notice_ids
            ).values_list("pk", flat=True)
        )

        safe_ids = [
            notice_id
            for notice_id in notice_ids
            if notice_id in approved_ids
        ]

        paginator = Paginator(
            safe_ids,
            data["page_size"],
        )

        try:

            page = paginator.page(
                data["page"]
            )

        except EmptyPage:

            return Response(
                {
                    "error": "Requested page does not exist."
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        notices = queryset.in_bulk(
            page.object_list
        )

        ordered_notices = [
            notices[notice_id]
            for notice_id in page.object_list
            if notice_id in notices
        ]

        results = CustomerNoticeSerializer(
            ordered_notices,
            many=True,
        ).data

        return Response({
            "count": paginator.count,
            "page": page.number,
            "page_size": data["page_size"],
            "total_pages": paginator.num_pages,
            "has_next": page.has_next(),
            "has_previous": page.has_previous(),
            "requires_property_verification": True,
            "property_identity_verified": False,
            "disclaimer": (
                PROPERTY_DISCLAIMER
                + " No matching notice does not "
                "establish clear property title."
            ),
            "results": results,
        })


class CustomerNoticeDetailView(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsActiveCustomer]
    throttle_classes = [CustomerDetailThrottle]



    def get(self, request, notice_id):

        notice = get_customer_notice(
            user=request.user,
            notice_id=notice_id,
        )

        serializer = CustomerNoticeSerializer(
            notice
        )

        return Response(serializer.data)
