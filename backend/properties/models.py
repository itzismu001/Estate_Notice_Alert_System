from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from decimal import Decimal

from companies.models import Company


class Property(models.Model):

    class PropertyType(models.TextChoices):
        AGRICULTURAL = "AGRICULTURAL", "Agricultural Land"
        RESIDENTIAL = "RESIDENTIAL", "Residential Land"
        COMMERCIAL = "COMMERCIAL", "Commercial Land"
        INDUSTRIAL = "INDUSTRIAL", "Industrial Land"
        CONVERTED = "CONVERTED", "Converted Land"
        OTHER = "OTHER", "Other"

    class MonitoringStatus(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        ACTIVE = "ACTIVE", "Active"
        PAUSED = "PAUSED", "Paused"
        ARCHIVED = "ARCHIVED", "Archived"

    class AreaUnit(models.TextChoices):
        ACRE = "ACRE", "Acres"
        GUNTA = "GUNTA", "Guntas"
        SQFT = "SQFT", "Square Feet"
        SQM = "SQM", "Square Metres"
        HECTARE = "HECTARE", "Hectares"
        OTHER = "OTHER", "Other"

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="properties",
    )

    property_code = models.CharField(
        max_length=50,
        unique=True,
    )

    project_name = models.CharField(max_length=255)

    property_type = models.CharField(
        max_length=30,
        choices=PropertyType.choices,
    )

    current_owner = models.CharField(max_length=500)

    previous_owner = models.CharField(
        max_length=500,
        blank=True,
    )

    state = models.CharField(
        max_length=100,
        default="Karnataka",
    )

    district = models.CharField(max_length=150)

    taluk = models.CharField(max_length=150)

    hobli = models.CharField(
        max_length=150,
        blank=True,
    )

    village = models.CharField(
        max_length=150,
        blank=True,
    )

    locality = models.CharField(
        max_length=255,
        blank=True,
    )

    address = models.TextField(blank=True)

    postal_code = models.CharField(
        max_length=10,
        blank=True,
    )

    land_extent = models.DecimalField(
        max_digits=16,
        decimal_places=4,
        validators=[
            MinValueValidator(Decimal("0.0001"))
        ],
        null=True,
        blank=True,
    )

    area_unit = models.CharField(
        max_length=20,
        choices=AreaUnit.choices,
        blank=True,
    )

    original_extent_text = models.CharField(
        max_length=255,
        blank=True,
        help_text="Example: 2 Acres 15 Guntas",
    )

    east_boundary = models.TextField(blank=True)
    west_boundary = models.TextField(blank=True)
    north_boundary = models.TextField(blank=True)
    south_boundary = models.TextField(blank=True)

    sale_deed_number = models.CharField(
        max_length=150,
        blank=True,
    )

    purchase_date = models.DateField(
        blank=True,
        null=True,
    )

    registration_date = models.DateField(
        blank=True,
        null=True,
    )

    sub_registrar_office = models.CharField(
        max_length=255,
        blank=True,
    )

    monitoring_status = models.CharField(
        max_length=20,
        choices=MonitoringStatus.choices,
        default=MonitoringStatus.DRAFT,
        db_index=True,
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        editable=False,
        related_name="registered_properties",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "registered_properties"
        verbose_name_plural = "Properties"
        ordering = ["-created_at"]

        indexes = [
            models.Index(
                fields=["company", "monitoring_status"],
                name="property_company_status_idx",
            ),
            models.Index(
                fields=["district", "taluk", "village"],
                name="property_location_idx",
            ),
        ]

    def clean(self):
        super().clean()

        self.property_code = self.property_code.strip().upper()

        errors = {}

        if not self.property_code:
            errors["property_code"] = "Property code is required."

        if self.purchase_date and self.purchase_date > timezone.localdate():
            errors["purchase_date"] = "Purchase date cannot be in the future."

        if self.registration_date and self.registration_date > timezone.localdate():
            errors["registration_date"] = "Registration date cannot be in the future."

        if self.land_extent is not None and not self.area_unit:
            errors["area_unit"] = "Select the measurement unit."

        if self.area_unit and self.land_extent is None:
            errors["land_extent"] = "Enter the land extent."

        if self.monitoring_status == self.MonitoringStatus.ACTIVE:

            if self.company_id and not Company.objects.filter(
                pk=self.company_id,
                status=Company.Status.ACTIVE,
            ).exists():
                errors["company"] = "The company must be active."

            if not (self.village.strip() or self.locality.strip()):
                errors["village"] = "Enter a village or locality."

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.property_code = self.property_code.strip().upper()
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.property_code} - {self.project_name}"


class PropertyIdentifier(models.Model):

    class IdentifierType(models.TextChoices):
        SURVEY = "SURVEY", "Survey Number"
        SITE = "SITE", "Site Number"
        PLOT = "PLOT", "Plot Number"
        KHATA = "KHATA", "Khata Number"
        PID = "PID", "Property Identification Number"
        ASSESSMENT = "ASSESSMENT", "Assessment Number"
        MUNICIPAL = "MUNICIPAL", "Municipal Number"
        TP = "TP", "Town Planning Number"
        OTHER = "OTHER", "Other"

    property = models.ForeignKey(
        Property,
        on_delete=models.CASCADE,
        related_name="identifiers",
    )

    identifier_type = models.CharField(
        max_length=30,
        choices=IdentifierType.choices,
    )

    value = models.CharField(
        max_length=150,
        help_text="Enter the identifier as shown in the document.",
    )

    hissa_number = models.CharField(
        max_length=50,
        blank=True,
        help_text="Optional subdivision for survey numbers.",
    )

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "property_identifiers"

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "property",
                    "identifier_type",
                    "value",
                    "hissa_number",
                ],
                name="unique_property_identifier",
            )
        ]

        indexes = [
            models.Index(
                fields=["identifier_type", "value"],
                name="property_identifier_idx",
            )
        ]

    def clean(self):
        super().clean()

        self.value = self.value.strip()
        self.hissa_number = self.hissa_number.strip()

        if not self.value:
            raise ValidationError({
                "value": "Identifier cannot be empty."
            })

        if (
            self.hissa_number
            and self.identifier_type != self.IdentifierType.SURVEY
        ):
            raise ValidationError({
                "hissa_number": "Hissa applies only to survey numbers."
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_identifier_type_display()} - {self.value}"


class PropertyRegistrationDraft(models.Model):

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        RETURNED = "RETURNED", "Returned"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="property_registration_drafts",
    )

    payload = models.JSONField(default=dict)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    revision = models.PositiveIntegerField(default=1)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="property_registration_drafts",
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="property_registration_reviews",
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    review_reason = models.TextField(blank=True)

    approved_property = models.OneToOneField(
        Property,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registration_draft",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "property_registration_drafts"
        ordering = ["-created_at", "-pk"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(revision__gt=0),
                name="property_draft_positive_revision",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "DRAFT",
                        "SUBMITTED",
                        "RETURNED",
                        "APPROVED",
                        "REJECTED",
                    ]
                ),
                name="property_draft_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="APPROVED",
                        approved_property__isnull=False,
                    )
                    |
                    (
                        ~models.Q(status="APPROVED")
                        & models.Q(
                            approved_property__isnull=True
                        )
                    )
                ),
                name="property_draft_approved_result",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        reviewed_by__isnull=True,
                        reviewed_at__isnull=True,
                    )
                    |
                    models.Q(
                        reviewed_by__isnull=False,
                        reviewed_at__isnull=False,
                    )
                ),
                name="property_draft_review_pair",
            ),
        ]

    def __str__(self):
        return f"Property draft #{self.pk} - {self.status}"


class PropertyRegistrationHistory(models.Model):

    draft = models.ForeignKey(
        PropertyRegistrationDraft,
        on_delete=models.PROTECT,
        related_name="history",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="property_draft_actions",
    )

    action = models.CharField(max_length=30)

    previous_status = models.CharField(
        max_length=20,
        blank=True,
    )

    new_status = models.CharField(max_length=20)

    revision = models.PositiveIntegerField()

    payload_snapshot = models.JSONField(default=dict)

    document_snapshot = models.JSONField(default=list)

    reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "property_registration_history"
        ordering = ["revision"]

        constraints = [
            models.UniqueConstraint(
                fields=["draft", "revision"],
                name="unique_property_draft_revision",
            ),
            models.CheckConstraint(
                condition=models.Q(revision__gt=0),
                name="property_history_positive_revision",
            ),
        ]

    def __str__(self):
        return f"Property draft {self.draft_id}: {self.action}"
