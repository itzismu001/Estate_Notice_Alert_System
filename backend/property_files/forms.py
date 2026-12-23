from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image
from django import forms

from .models import PropertyDocument


LIMIT = 10 * 1024 * 1024


def inspect_upload(upload):
    suffix = Path(upload.name).suffix.lower()
    formats = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
    if suffix not in (*formats, ".pdf"):
        raise forms.ValidationError("Choose a PDF, JPEG or PNG.")
    if upload.size > LIMIT:
        raise forms.ValidationError("File exceeds 10 MiB.")
    upload.seek(0)
    data = upload.read(LIMIT + 1)
    if not data or len(data) > LIMIT:
        raise forms.ValidationError("Choose a nonempty file up to 10 MiB.")
    try:
        if suffix == ".pdf":
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
                raise ValueError
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                if (not pdf.is_pdf or pdf.needs_pass or pdf.is_repaired
                        or not 1 <= pdf.page_count <= 200 or pdf.embfile_count()):
                    raise ValueError
                for page in pdf:
                    if page.rect.is_empty:
                        raise ValueError
        else:
            with Image.open(BytesIO(data), formats=[formats[suffix]]) as image:
                if image.width * image.height > 24000000 or getattr(image, "n_frames", 1) != 1:
                    raise ValueError
                image.verify()
            with Image.open(BytesIO(data), formats=[formats[suffix]]) as image:
                image.load()
    except Exception as error:
        raise forms.ValidationError(
            "Invalid or unsupported file. Use a readable PDF up to 200 pages "
            "without passwords or attachments, or a single image up to 24 MP."
        ) from error
    return data, suffix


class DocumentForm(forms.ModelForm):
    upload = forms.FileField(help_text="PDF, JPG or PNG. Maximum 10 MiB.")

    class Meta:
        model = PropertyDocument
        fields = ("property", "category", "reference", "document_date", "upload")

    def clean(self):
        cleaned = super().clean()
        upload = cleaned.get("upload")
        record = cleaned.get("property")
        if upload and record:
            data, extension = inspect_upload(upload)
            digest = sha256(data).hexdigest()
            if PropertyDocument.objects.filter(property=record, sha256=digest).exists():
                self.add_error("upload", "This property already has a copy of the file.")
            else:
                self.instance.content = data
                self.instance.extension = extension
                self.instance.original_name = upload.name
                self.instance.size_bytes = len(data)
                self.instance.sha256 = digest
        return cleaned
