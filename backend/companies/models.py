from django.conf import settings
from django.db import models


class Company(models.Model):

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"

    name = models.CharField(max_length=255)

    company_code = models.CharField(
        max_length=50,
        unique=True,
    )

    registration_number = models.CharField(
        max_length=100,
        blank=True,
    )

    contact_person = models.CharField(max_length=255)

    email = models.EmailField()

    phone = models.CharField(max_length=20)

    address = models.TextField()

    city = models.CharField(max_length=100)

    state = models.CharField(
        max_length=100,
        default="Karnataka",
    )

    postal_code = models.CharField(max_length=10)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        editable=False,
        related_name="registered_companies",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "companies"
        ordering = ["name"]

    def clean(self):
        super().clean()
        self.company_code = self.company_code.strip().upper()
        self.name = self.name.strip()

    def save(self, *args, **kwargs):
        self.company_code = self.company_code.strip().upper()
        self.name = self.name.strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.company_code} - {self.name}"


class CompanyMembership(models.Model):

    class Role(models.TextChoices):
        COMPANY_ADMIN = "COMPANY_ADMIN", "Company Administrator"
        VIEWER = "VIEWER", "Viewer"

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="memberships",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_memberships",
    )

    role = models.CharField(
        max_length=30,
        choices=Role.choices,
        default=Role.VIEWER,
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "company_memberships"

        constraints = [
            models.UniqueConstraint(
                fields=["company", "user"],
                name="unique_company_membership",
            )
        ]

    def __str__(self):
        return f"{self.company.name} - {self.user}"
