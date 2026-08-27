"""Services for sending evidence to the standards-analysis webhook."""

import json
import mimetypes
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from django.conf import settings

WEBHOOK_TIMEOUT_SECONDS = 90


def analyze_evidence(evidence):
    """Send evidence to the configured webhook and return its JSON response."""
    webhook_url = settings.EVIDENCE_ANALYSIS_WEBHOOK_URL
    if not webhook_url:
        raise ValueError("EVIDENCE_ANALYSIS_WEBHOOK_URL is not configured.")

    request = _build_multipart_request(webhook_url, evidence)

    try:
        with urlopen(request, timeout=WEBHOOK_TIMEOUT_SECONDS) as response:
            response_body = response.read().decode("utf-8")
    except HTTPError as error:
        raise ValueError(f"Webhook returned HTTP {error.code}.") from error
    except URLError as error:
        raise ValueError(f"Unable to reach webhook: {error.reason}") from error

    if not response_body:
        return {}

    try:
        response_payload = json.loads(response_body)
    except json.JSONDecodeError as error:
        raise ValueError("Webhook returned invalid JSON.") from error

    if not isinstance(response_payload, list):
        raise ValueError("Webhook response must be a JSON array.")
    return response_payload


def extract_standards_met(webhook_response):
    """Validate n8n's response and return its standards in a single list."""
    standards_met = []
    required_fields = {
        "standard_number",
        "standard_title",
        "focus_area_or_element",
        "how_the_lesson_meets_the_standard",
        "confidence_score",
    }

    for response_item in webhook_response:
        if not isinstance(response_item, dict) or not isinstance(
            response_item.get("standards_met"), list
        ):
            raise ValueError("Webhook response items must contain a standards_met list.")

        for standard in response_item["standards_met"]:
            if not isinstance(standard, dict) or not required_fields.issubset(standard):
                raise ValueError("Webhook returned a standard with missing required fields.")
            standards_met.append(standard)

    return standards_met


def _build_multipart_request(webhook_url, evidence):
    """Build a request n8n receives with `binary.image` and `binary.lesson_plan`."""
    boundary = f"----EvidenceWebhook{uuid4().hex}"
    fields = {
        "evidence_id": str(evidence.pk),
        "title": evidence.title,
        "type": evidence.type,
        "type_description": evidence.type_description,
        "class_names": json.dumps(_class_names(evidence)),
        "description": evidence.description,
    }
    body = []
    for name, value in fields.items():
        body.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode("utf-8"),
                b"\r\n",
            ]
        )

    _append_file_field(body, boundary, "image", evidence.images)
    _append_file_field(body, boundary, "lesson_plan", evidence.lesson_plan)
    body.append(f"--{boundary}--\r\n".encode())
    request_body = b"".join(body)
    return Request(
        webhook_url,
        data=request_body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Content-Length": str(len(request_body)),
        },
        method="POST",
    )


def _class_names(evidence):
    if not evidence.pk:
        return []
    return list(evidence.classes.values_list("name", flat=True))


def _append_file_field(body, boundary, field_name, uploaded_file):
    """Append a stored model file as a binary multipart field."""
    uploaded_file.open("rb")
    try:
        file_data = uploaded_file.read()
    finally:
        uploaded_file.close()

    file_name = Path(uploaded_file.name).name
    content_type = mimetypes.guess_type(file_name)[0] or "application/octet-stream"
    safe_name = file_name.replace("\\", "_").replace('"', "_")
    body.extend(
        [
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{field_name}"; filename="{safe_name}"\r\n'.encode(),
            f"Content-Type: {content_type}\r\n\r\n".encode(),
            file_data,
            b"\r\n",
        ]
    )
