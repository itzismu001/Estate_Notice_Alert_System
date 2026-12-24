from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.views.decorators.http import require_http_methods

from matching.models import PropertyMatch
from monitoring.services.match_review import review_property_match
from monitoring.services.match_provenance import is_match_provenance_current


class MatchReviewForm(forms.Form):
    expected_status = forms.CharField(widget=forms.HiddenInput)

    decision = forms.ChoiceField(choices=[
        ("CONFIRMED", "Confirm match"),
        ("REJECTED", "Reject match"),
        ("NEEDS_INFORMATION", "Needs more information"),
    ])

    remarks = forms.CharField(
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 4}),
    )

    confirm = forms.BooleanField(
        label="I have inspected the original notice and matching evidence."
    )


def can_review(request):
    return (
        request.user.is_active
        and request.user.is_staff
        and request.user.has_perm("monitoring.review_propertymatch")
        and request.user.has_perm("matching.view_propertymatch")
    )


@require_http_methods(["GET", "POST"])
def match_review_view(request, pk):
    if not can_review(request):
        raise PermissionDenied

    match = get_object_or_404(
        PropertyMatch.objects.select_related(
            "property", "property__company", "notice"
        ),
        pk=pk,
    )

    form = MatchReviewForm(
        request.POST if request.method == "POST" else None,
        initial={"expected_status": match.review_status},
    )

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data

        try:
            result = review_property_match(
                match_id=match.pk,
                administrator=request.user,
                decision=data["decision"],
                remarks=data["remarks"],
                expected_status=data["expected_status"],
            )

        except ValidationError as exc:
            form.add_error(None, exc)

        else:
            messages.success(
                request,
                f"Review recorded: {result['review_status']}. "
                f"In-app alert ID: {result['alert_id'] or 'None'}."
            )

            return redirect(
                "admin:monitoring_property_match_review",
                pk=match.pk,
            )

    return TemplateResponse(
        request,
        "monitoring/match_review.html",
        {
            **admin.site.each_context(request),
            "title": f"Review property match #{match.pk}",
            "match": match,
            "evidence": match.evidence.all(),
            "history": match.verification_history.order_by("-pk"),
            "provenance_current": is_match_provenance_current(match),
            "form": form,
            "reviewable": match.review_status in (
                "PENDING_REVIEW", "NEEDS_INFORMATION"
            ),
        },
    )
