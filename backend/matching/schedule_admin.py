from types import SimpleNamespace
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path
from django.views.decorators.http import require_http_methods

from notices.models import Notice
from .models import ScheduleAssociationReview as Review
from .services.review_hints import suggest_review_hints
from .services.verified_associations import record_review, review_snapshot


class DecisionForm(forms.Form):
    digest = forms.CharField(widget=forms.HiddenInput)
    revision = forms.IntegerField(widget=forms.HiddenInput)
    decision = forms.ChoiceField(choices=[("VERIFIED", "Verify"), ("REVOKED", "Revoke")],
                                 widget=forms.HiddenInput)
    reason = forms.CharField(max_length=1500, widget=forms.Textarea(attrs={"rows": 3}))
    confirm = forms.BooleanField(label="I checked the source and confirm this decision.")


@admin.register(Review)
class ScheduleReviewAdmin(admin.ModelAdmin):
    def has_view_permission(self, request, obj=None):
        u = request.user
        return u.is_active and u.is_staff and u.has_perm("matching.verify_schedule_associations")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        wrap = self.admin_site.admin_view
        return [
            path("", wrap(require_http_methods(["GET"])(self.changelist_view)),
                 name="matching_scheduleassociationreview_changelist"),
            path("<int:pk>/review/", wrap(require_http_methods(["GET", "POST"])(self.review)),
                 name="matching_schedule_review"),
        ]

    def render(self, request, **data):
        if not self.has_view_permission(request):
            raise PermissionDenied
        return TemplateResponse(request, "matching/schedule_review.html",
                                {**self.admin_site.each_context(request), **data})

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        q = request.GET.get("q", "").strip()[:100]
        records = Notice.objects.order_by("-pk")
        if q.isascii() and q.isdigit() and len(q) <= 18:
            records = records.filter(pk=int(q))
        elif q:
            records = records.filter(title__icontains=q)
        page = Paginator(records, 25).get_page(request.GET.get("page"))
        return self.render(request, title="Property schedule review", page=page, q=q)

    def review(self, request, pk):
        if not self.has_view_permission(request):
            raise PermissionDenied
        try:
            snap = review_snapshot(notice_id=pk, reviewer=request.user)
        except Notice.DoesNotExist:
            raise Http404
        rows = snap["entities"]
        notice = snap["notice"]
        history = Review.objects.filter(notice=notice).select_related("reviewer").order_by("-pk")
        last = history.first()
        active = bool(last and last.decision == "VERIFIED")
        state = ("Current verification" if active and last.evidence_digest == snap["digest"]
                 and notice.status == "APPROVED" else "Stale verification" if active else "Unverified")
        report = suggest_review_hints(SimpleNamespace(
            pk=pk, notice_text=notice.notice_text, entities=SimpleNamespace(all=lambda: rows)))
        hints = {h["entity_id"]: h for h in report["suggestions"] + report["unresolved"]}
        previous = dict(last.assignments) if active else {}
        data = request.POST if request.method == "POST" else None
        form = DecisionForm(data, initial={"digest": snap["digest"], "revision": snap["revision"]})
        items = []
        owner_checks = []

        for owner in rows:

            if owner.entity_type == "OWNER":

                name = f"owner_check_{owner.pk}"

                form.fields[name] = forms.BooleanField(
                    required=False,
                    label=(
                        f"#{owner.pk} {owner.value} — "
                        "I checked the name and role against the source "
                        "and linked this reference to its property schedule. "
                        "Ownership remains unverified."
                    ),
                )

                owner_checks.append((owner, form[name]))
        for row in rows:
            key = f"entity_{row.pk}"
            form.fields[key] = forms.CharField(max_length=64, required=False,
                                               label=f"Schedule for entity {row.pk}")
            items.append((row, hints.get(row.pk), previous.get(row.pk), form[key]))
        if data is not None and form.is_valid():
            d = form.cleaned_data
            links = [[row.pk, d[f"entity_{row.pk}"]] for row in rows]
            try:
                record_review(notice_id=pk, reviewer=request.user, expected_digest=d["digest"],
                              expected_revision=d["revision"], decision=d["decision"],
                              assignments=links if d["decision"] == "VERIFIED" else [],
                              reviewed_owner_ids=[
                                  o.pk for o, field in owner_checks
                                  if d[field.name]
                              ],
                              reason=d["reason"])
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "Review recorded. No customer alert was sent.")
                return redirect("admin:matching_schedule_review", pk=pk)
        return self.render(request, title=f"Review notice {pk}", notice=notice, form=form,
                           state=state, items=items, owner_checks=owner_checks, history=history[:25], report=report,
                           allow_verify=bool(rows and notice.status == "APPROVED"), active=active)
