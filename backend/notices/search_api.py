from django.core.paginator import Paginator, EmptyPage

from rest_framework import status
from rest_framework.response import Response

from notices.search_serializers import (
    PropertySearchSerializer,
)

from notices.services.property_search import (
    SearchCriterion,
    search_notices,
)


def execute_property_search(request):

    serializer = PropertySearchSerializer(
        data=request.data
    )

    serializer.is_valid(raise_exception=True)

    data = serializer.validated_data

    criteria = [
        SearchCriterion(**criterion)
        for criterion in data["criteria"]
    ]

    results = search_notices(
        criteria,
        match_mode=data["match_mode"],
        notice_type=data.get("notice_type"),
    )

    paginator = Paginator(
        results,
        data["page_size"],
    )

    try:
        page = paginator.page(data["page"])

    except EmptyPage:
        return Response(
            {
                "error": "Requested page does not exist."
            },
            status=status.HTTP_404_NOT_FOUND,
        )

    return Response(
        {
            "count": paginator.count,
            "page": page.number,
            "page_size": data["page_size"],
            "total_pages": paginator.num_pages,
            "has_next": page.has_next(),
            "has_previous": page.has_previous(),
            "match_mode": data["match_mode"],
            "criteria_count": len(criteria),
            "requires_property_verification": True,
            "disclaimer": (
                "Search results are potential notice matches. "
                "A match does not establish property identity "
                "or ownership. No matching notice does not "
                "establish clear property title."
            ),
            "results": list(page.object_list),
        },
        status=status.HTTP_200_OK,
    )
