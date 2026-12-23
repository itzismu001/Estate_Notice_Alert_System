from io import BytesIO

import pymupdf
from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from companies.models import Company
from properties.models import Property
from .models import PropertyDocument


class DocumentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = get_user_model().objects.create_user(
            username="file-admin", is_staff=True, is_superuser=True,
        )
        company = Company.objects.create(
            name="Example", company_code="DOC001", contact_person="Test",
            email="test@example.com", phone="0000000000", address="Example",
            city="Bengaluru", postal_code="560001",
        )
        cls.record = Property.objects.create(
            company=company, property_code="D001", project_name="Demo",
            current_owner="Example", district="Bengaluru", taluk="North",
            village="Example", property_type="RESIDENTIAL",
        )

    def setUp(self):
        self.client.force_login(self.staff)
        self.add = reverse("admin:property_files_propertydocument_add")
        with pymupdf.open() as pdf:
            pdf.new_page()
            self.pdf = pdf.tobytes()

    def upload(self, name="test.pdf", data=None):
        return self.client.post(self.add, {
            "property": self.record.pk, "category": "DEED",
            "upload": SimpleUploadedFile(name, self.pdf if data is None else data),
            "_save": "Save",
        })

    def create(self):
        self.assertEqual(self.upload().status_code, 302)
        obj = PropertyDocument.objects.get()
        return reverse("admin:property_files_download", args=[obj.pk])

    def test_pdf_roundtrip(self):
        url = self.create()
        obj = PropertyDocument.objects.get()
        self.assertEqual(obj.uploaded_by, self.staff)
        self.assertEqual(obj.property, self.record)
        self.assertIn("content", obj.get_deferred_fields())
        detail = reverse("admin:property_files_propertydocument_change", args=[obj.pk])
        self.assertContains(self.client.get(detail), "Download")
        response = self.client.get(url)
        self.assertEqual(response.content, self.pdf)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("no-store", response["Cache-Control"])

    def test_images(self):
        for ext, fmt in [("jpg", "JPEG"), ("png", "PNG")]:
            stream = BytesIO()
            Image.new("RGB", (10, 10)).save(stream, format=fmt)
            self.assertEqual(self.upload("a." + ext, stream.getvalue()).status_code, 302)
        self.assertEqual(PropertyDocument.objects.count(), 2)

    def test_duplicate(self):
        self.create()
        self.assertContains(self.upload("renamed.pdf"), "already has a copy")
        self.assertEqual(PropertyDocument.objects.count(), 1)

    def test_wrong_extension(self):
        self.assertEqual(self.upload("test.png").status_code, 200)
        self.assertFalse(PropertyDocument.objects.exists())

    def test_broken_pdf(self):
        self.assertEqual(self.upload(data=b"%PDF-1.4 invalid %%EOF").status_code, 200)
        self.assertFalse(PropertyDocument.objects.exists())

    def test_too_large(self):
        self.assertContains(self.upload(data=b"x" * 10485761), "exceeds 10 MiB")
        self.assertFalse(PropertyDocument.objects.exists())

    def test_no_customer_access(self):
        url = self.create()
        self.client.force_login(get_user_model().objects.create_user(username="buyer"))
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.upload().status_code, 302)
        self.assertEqual(PropertyDocument.objects.count(), 1)

    def test_no_anonymous_download(self):
        url = self.create()
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_staff_without_download_permission(self):
        url = self.create()
        self.client.force_login(get_user_model().objects.create_user(
            username="limited", is_staff=True,
        ))
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_missing_document(self):
        url = reverse("admin:property_files_download", args=[999999])
        self.assertEqual(self.client.get(url).status_code, 404)
