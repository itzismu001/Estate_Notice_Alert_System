from django.conf import settings
from django.db import models


class DocumentManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().defer("content")


class PropertyDocument(models.Model):
    class Kind(models.TextChoices):
        DEED = "DEED", "Sale deed"
        RTC = "RTC", "RTC / Pahani"
        KHATA = "KHATA", "Khata certificate"
        EC = "EC", "Encumbrance certificate"
        SKETCH = "SKETCH", "Survey sketch"
        CONVERSION = "CONVERSION", "Conversion order"
        MUTATION = "MUTATION", "Mutation extract"
        TAX = "TAX", "Tax receipt"
        AGREEMENT = "AGREEMENT", "Purchase agreement"
        OTHER = "OTHER", "Other"

    property = models.ForeignKey(
        "properties.Property", on_delete=models.PROTECT,
        related_name="supporting_documents",
    )
    category = models.CharField(max_length=16, choices=Kind.choices)
    reference = models.CharField(max_length=150, blank=True)
    document_date = models.DateField(null=True, blank=True)
    original_name = models.CharField(max_length=255, editable=False)
    extension = models.CharField(max_length=5, editable=False)
    size_bytes = models.PositiveIntegerField(editable=False)
    sha256 = models.CharField(max_length=64, editable=False)
    content = models.BinaryField(editable=False)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, editable=False,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    objects = DocumentManager()

    class Meta:
        ordering = ["-uploaded_at"]
        constraints = [
            models.UniqueConstraint(fields=["property", "sha256"],
                                    name="unique_property_file_hash"),
            models.CheckConstraint(condition=models.Q(size_bytes__range=(1, 10485760)),
                                   name="property_file_size_bounds"),
        ]
        permissions = [("download_propertydocument", "Can download property documents")]

    def __str__(self):
        return f"{self.property_id} / {self.get_category_display()} / {self.pk}"


class PropertyDraftDocument(models.Model):

    draft = models.ForeignKey(
        "properties.PropertyRegistrationDraft",
        on_delete=models.PROTECT,
        related_name="supporting_documents",
    )

    category = models.CharField(
        max_length=16,
        choices=PropertyDocument.Kind.choices,
    )

    reference = models.CharField(
        max_length=150,
        blank=True,
    )

    document_date = models.DateField(
        null=True,
        blank=True,
    )

    original_name = models.CharField(
        max_length=255,
        editable=False,
    )

    extension = models.CharField(
        max_length=5,
        editable=False,
    )

    size_bytes = models.PositiveIntegerField(
        editable=False,
    )

    sha256 = models.CharField(
        max_length=64,
        editable=False,
    )

    content = models.BinaryField(editable=False)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_property_draft_documents",
        editable=False,
    )

    uploaded_at = models.DateTimeField(auto_now_add=True)

    removed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="removed_property_draft_documents",
    )

    objects = DocumentManager()

    class Meta:
        db_table = "property_draft_documents"
        ordering = ["-uploaded_at", "-pk"]

        constraints = [
            models.UniqueConstraint(
                fields=["draft", "sha256"],
                condition=models.Q(removed_at__isnull=True),
                name="unique_active_draft_file_hash",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    size_bytes__range=(1, 10485760)
                ),
                name="draft_property_file_size_bounds",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        removed_at__isnull=True,
                        removed_by__isnull=True,
                    )
                    |
                    models.Q(
                        removed_at__isnull=False,
                        removed_by__isnull=False,
                    )
                ),
                name="draft_document_removal_pair",
            ),
        ]

    def __str__(self):
        return f"Draft {self.draft_id} / Document {self.pk}"
