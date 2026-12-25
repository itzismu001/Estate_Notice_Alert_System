from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator, validate_email, validate_email
from django.db.models.functions import Lower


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


class CompanyContact(models.Model):

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="contacts",
    )

    name = models.CharField(max_length=255)

    designation = models.CharField(
        max_length=150,
        blank=True,
    )

    email = models.EmailField(
        max_length=254,
        blank=True,
    )

    phone_number = models.CharField(
        max_length=16,
        blank=True,
        validators=[
            RegexValidator(
                regex=r"^[+][1-9][0-9]{7,14}$",
                message=(
                    "Enter an international phone number "
                    "with country code, for example +919876543210."
                ),
            ),
        ],
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        editable=False,
        related_name="created_company_contacts",
    )

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        editable=False,
        related_name="updated_company_contacts",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "company_contacts"

        ordering = ["name", "pk"]

        indexes = [
            models.Index(
                fields=["company", "is_active"],
                name="company_contact_active_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=(
                    ~models.Q(email="")
                    | ~models.Q(phone_number="")
                ),
                name="company_contact_has_destination",
            ),
            models.UniqueConstraint(
                models.F("company"),
                Lower("email"),
                condition=~models.Q(email=""),
                name="unique_company_contact_email",
            ),
            models.UniqueConstraint(
                fields=["company", "phone_number"],
                condition=~models.Q(phone_number=""),
                name="unique_company_contact_phone",
            ),
        ]

    def normalize_fields(self):

        self.name = self.name.strip()
        self.designation = self.designation.strip()
        self.email = self.email.strip().lower()
        self.phone_number = self.phone_number.strip()

    def clean_fields(self, exclude=None):

        self.normalize_fields()

        super().clean_fields(exclude=exclude)

    def clean(self):

        super().clean()

        self.normalize_fields()

        errors = {}

        if not self.name:
            errors["name"] = "Contact name is required."

        if not self.email and not self.phone_number:
            errors["email"] = (
                "Provide at least one contact destination."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):

        self.full_clean()

        super().save(*args, **kwargs)

    def __str__(self):

        return f"{self.company.company_code} - {self.name}"


class CompanyContactConsent(models.Model):

    class Channel(models.TextChoices):

        WHATSAPP = "WHATSAPP", "WhatsApp"
        EMAIL = "EMAIL", "Email"

    class Status(models.TextChoices):

        PENDING = "PENDING", "Pending"
        GRANTED = "GRANTED", "Granted"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"
        INVALIDATED = "INVALIDATED", "Invalidated"

    contact = models.ForeignKey(
        CompanyContact,
        on_delete=models.PROTECT,
        related_name="consents",
    )

    channel = models.CharField(
        max_length=20,
        choices=Channel.choices,
    )

    destination = models.CharField(
        max_length=254,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    consent_text = models.TextField(blank=True)

    consented_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    verification_reference = models.CharField(
        max_length=500,
        blank=True,
    )

    withdrawn_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    revision = models.PositiveIntegerField(default=1)

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        editable=False,
        related_name="updated_contact_consents",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:

        db_table = "company_contact_consents"

        constraints = [
            models.UniqueConstraint(
                fields=["contact", "channel"],
                name="unique_contact_channel_consent",
            ),
            models.CheckConstraint(
                condition=models.Q(revision__gte=1),
                name="contact_consent_positive_revision",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    channel__in=["WHATSAPP", "EMAIL"]
                ),
                name="contact_consent_valid_channel",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "PENDING",
                        "GRANTED",
                        "WITHDRAWN",
                        "INVALIDATED",
                    ]
                ),
                name="contact_consent_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status="GRANTED")
                    | (
                        models.Q(
                            consented_at__isnull=False,
                            withdrawn_at__isnull=True,
                        )
                        & ~models.Q(consent_text="")
                    )
                ),
                name="contact_consent_grant_details",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        verified_at__isnull=True,
                        verification_reference="",
                    )
                    | (
                        models.Q(verified_at__isnull=False)
                        & ~models.Q(verification_reference="")
                    )
                ),
                name="contact_consent_verification_pair",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status="WITHDRAWN")
                    | models.Q(withdrawn_at__isnull=False)
                ),
                name="contact_consent_withdrawal_time",
            ),
        ]

        indexes = [
            models.Index(
                fields=["contact", "status"],
                name="contact_consent_status_idx",
            ),
        ]

    def normalize_fields(self):

        self.destination = self.destination.strip()
        self.consent_text = self.consent_text.strip()

        self.verification_reference = (
            self.verification_reference.strip()
        )

        if self.channel == self.Channel.EMAIL:
            self.destination = self.destination.lower()

    def clean_fields(self, exclude=None):

        self.normalize_fields()

        super().clean_fields(exclude=exclude)

    def clean(self):

        super().clean()

        self.normalize_fields()

        if self.channel == self.Channel.EMAIL:

            validate_email(self.destination)

        elif self.channel == self.Channel.WHATSAPP:

            RegexValidator(
                regex=r"^[+][1-9][0-9]{7,14}$",
                message="Invalid international phone number.",
            )(self.destination)

        if self.contact_id and self.status in [
            self.Status.PENDING,
            self.Status.GRANTED,
        ]:

            contact = CompanyContact.objects.filter(
                pk=self.contact_id,
            ).first()

            if contact is not None:

                expected_destination = (
                    contact.email
                    if self.channel == self.Channel.EMAIL
                    else contact.phone_number
                )

                if self.destination != expected_destination:

                    raise ValidationError({
                        "destination": (
                            "Destination must match the "
                            "current contact details."
                        ),
                    })

    def save(self, *args, **kwargs):

        self.full_clean()

        super().save(*args, **kwargs)

    def __str__(self):

        return (
            f"Contact {self.contact_id} "
            f"- {self.channel} - {self.status}"
        )


class CompanyContactConsentHistory(models.Model):

    class Action(models.TextChoices):

        CREATED = "CREATED", "Created"
        GRANTED = "GRANTED", "Granted"
        VERIFIED = "VERIFIED", "Verified"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"
        INVALIDATED = "INVALIDATED", "Invalidated"

        VERIFICATION_REVOKED = (
            "VERIFICATION_REVOKED",
            "Verification revoked",
        )

    consent = models.ForeignKey(
        CompanyContactConsent,
        on_delete=models.PROTECT,
        related_name="history",
    )

    action = models.CharField(
        max_length=30,
        choices=Action.choices,
    )

    revision = models.PositiveIntegerField()

    previous_status = models.CharField(
        max_length=20,
        choices=CompanyContactConsent.Status.choices,
        blank=True,
    )

    new_status = models.CharField(
        max_length=20,
        choices=CompanyContactConsent.Status.choices,
    )

    destination = models.CharField(max_length=254)

    consent_text = models.TextField(blank=True)

    verification_reference = models.CharField(
        max_length=500,
        blank=True,
    )

    consented_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    withdrawn_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    reason = models.TextField()

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contact_consent_actions",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:

        db_table = "company_contact_consent_history"

        ordering = ["-created_at", "-pk"]

        constraints = [
            models.UniqueConstraint(
                fields=["consent", "revision"],
                name="unique_contact_consent_history_revision",
            ),
            models.CheckConstraint(
                condition=models.Q(revision__gte=1),
                name="contact_history_positive_revision",
            ),
        ]

    def __str__(self):

        return f"Consent {self.consent_id} - {self.action}"


class InternalAccountInvitation(models.Model):
    """Single-use invitation for an internal EstateGuard account."""

    email = models.EmailField(max_length=254)

    token_hash = models.CharField(
        max_length=64,
        unique=True,
        editable=False,
    )

    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.PROTECT,
        related_name="internal_account_invitations",
    )

    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issued_internal_invitations",
    )

    issued_at = models.DateTimeField(auto_now_add=True)

    expires_at = models.DateTimeField()

    used_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    used_by = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="accepted_internal_invitation",
    )

    revoked_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="revoked_internal_invitations",
    )

    class Meta:
        db_table = "internal_account_invitations"

        ordering = ["-issued_at"]

        constraints = [
            models.UniqueConstraint(
                models.functions.Lower("email"),
                condition=models.Q(
                    used_at__isnull=True,
                    revoked_at__isnull=True,
                ),
                name="unique_open_internal_invite_email",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        used_at__isnull=True,
                        used_by__isnull=True,
                    )
                    |
                    models.Q(
                        used_at__isnull=False,
                        used_by__isnull=False,
                    )
                ),
                name="internal_invite_used_pair",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        revoked_at__isnull=True,
                        revoked_by__isnull=True,
                    )
                    |
                    models.Q(
                        revoked_at__isnull=False,
                        revoked_by__isnull=False,
                    )
                ),
                name="internal_invite_revoked_pair",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(used_at__isnull=True)
                    |
                    models.Q(revoked_at__isnull=True)
                ),
                name="internal_invite_terminal_state",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    expires_at__gt=models.F("issued_at")
                ),
                name="internal_invite_valid_expiry",
            ),
        ]

    def __str__(self):
        return f"Internal invitation #{self.pk}"


class CompanyRegistrationDraft(models.Model):

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        RETURNED = "RETURNED", "Returned"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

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
        related_name="company_registration_drafts",
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="company_registration_reviews",
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    review_reason = models.TextField(blank=True)

    approved_company = models.OneToOneField(
        Company,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registration_draft",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "company_registration_drafts"

        ordering = ["-created_at"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(revision__gt=0),
                name="company_draft_positive_revision",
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
                name="company_draft_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="APPROVED",
                        approved_company__isnull=False,
                    )
                    |
                    (
                        ~models.Q(status="APPROVED")
                        & models.Q(
                            approved_company__isnull=True
                        )
                    )
                ),
                name="company_draft_approved_result",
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
                name="company_draft_review_pair",
            ),
        ]

    def __str__(self):
        return f"Company registration draft #{self.pk}"


class CompanyRegistrationHistory(models.Model):

    draft = models.ForeignKey(
        CompanyRegistrationDraft,
        on_delete=models.PROTECT,
        related_name="history",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="company_draft_actions",
    )

    action = models.CharField(max_length=20)

    previous_status = models.CharField(
        max_length=20,
        blank=True,
    )

    new_status = models.CharField(max_length=20)

    revision = models.PositiveIntegerField()

    payload_snapshot = models.JSONField(default=dict)

    reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "company_registration_history"

        ordering = ["revision"]

        constraints = [
            models.UniqueConstraint(
                fields=["draft", "revision"],
                name="unique_company_draft_revision",
            ),
            models.CheckConstraint(
                condition=models.Q(revision__gt=0),
                name="company_history_positive_revision",
            ),
        ]
