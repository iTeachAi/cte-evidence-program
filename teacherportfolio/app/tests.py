from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from .models import AcademicYear, Evidence, EvidenceStandard, TeachingClass, UserProfile
from .services import _build_multipart_request, extract_standards_met

GIF_BYTES = (
    b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01"
    b"\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


class EvidenceCreateViewTests(TestCase):
    def setUp(self):
        self.media_directory = TemporaryDirectory()
        self.media_settings = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.media_settings.enable()
        self.addCleanup(self.media_settings.disable)
        self.addCleanup(self.media_directory.cleanup)

    def test_home_displays_registered_educator(self):
        user = User.objects.create_user(username="maria", password="strong-password-123")
        UserProfile.objects.create(
            user=user,
            display_name="Maria Rivera",
            image=SimpleUploadedFile("maria.gif", GIF_BYTES, content_type="image/gif"),
        )
        TeachingClass.objects.create(profile=user.userprofile, name="Computer Discoveries")

        response = self.client.get("/app/")

        self.assertContains(response, "RBMS CTE Department")
        self.assertContains(response, "Maria Rivera")
        self.assertContains(response, "Computer Discoveries")
        self.assertContains(response, "/app/portfolio/maria/")

    def test_registration_creates_profile_and_signs_user_in(self):
        response = self.client.post(
            "/app/register/",
            {
                "username": "maria",
                "email": "maria@example.com",
                "display_name": "Maria Rivera",
                "class_names": "Computer Discoveries, Robotics",
                "profile_image": SimpleUploadedFile(
                    "maria.gif", GIF_BYTES, content_type="image/gif"
                ),
                "password1": "strong-password-123",
                "password2": "strong-password-123",
            },
        )

        self.assertRedirects(response, "/app/portfolio/maria/", fetch_redirect_response=False)
        profile = UserProfile.objects.get(user__username="maria")
        self.assertEqual(profile.display_name, "Maria Rivera")
        self.assertEqual(
            list(profile.teaching_classes.values_list("name", flat=True)),
            ["Computer Discoveries", "Robotics"],
        )

    def test_teacher_can_manage_multiple_class_names(self):
        user = User.objects.create_user(username="maria", password="strong-password-123")
        profile = UserProfile.objects.create(
            user=user,
            display_name="Maria Rivera",
            image=SimpleUploadedFile("maria.gif", GIF_BYTES, content_type="image/gif"),
        )
        TeachingClass.objects.create(profile=profile, name="Robotics")
        self.client.force_login(user)

        response = self.client.post(
            "/app/my-classes/",
            {"class_names": "Computer Discoveries\nEngineering Design"},
        )

        self.assertRedirects(response, "/app/portfolio/maria/", fetch_redirect_response=False)
        self.assertEqual(
            list(profile.teaching_classes.values_list("name", flat=True)),
            ["Computer Discoveries", "Engineering Design"],
        )

    def test_evidence_submission_requires_login(self):
        response = self.client.post("/app/evidence/")

        self.assertRedirects(response, "/app/login/?next=/app/evidence/", fetch_redirect_response=False)

    @patch("app.views.analyze_evidence")
    def test_persists_webhook_analysis(self, analyze_evidence):
        analyze_evidence.return_value = [
            {
                "standards_met": [
                    {
                        "standard_number": "STANDARD 4",
                        "standard_title": "Teachers Facilitate Learning for Their Students",
                        "focus_area_or_element": "Teachers use varied instructional methods.",
                        "how_the_lesson_meets_the_standard": "The lesson includes collaborative planning and testing.",
                        "confidence_score": 0.9,
                    }
                ]
            }
        ]
        image = SimpleUploadedFile(
            "evidence.gif",
            BytesIO(GIF_BYTES).getvalue(),
            content_type="image/gif",
        )
        lesson_plan = SimpleUploadedFile(
            "lesson-plan.pdf",
            b"A lesson plan document",
            content_type="application/pdf",
        )
        user = User.objects.create_user(username="maria", password="strong-password-123")
        profile = UserProfile.objects.create(
            user=user,
            display_name="Maria Rivera",
            image=SimpleUploadedFile("maria.gif", GIF_BYTES, content_type="image/gif"),
        )
        teaching_class = TeachingClass.objects.create(
            profile=profile,
            name="Computer Discoveries",
        )
        self.client.force_login(user)

        response = self.client.post(
            "/app/evidence/",
            {
                "title": "Foil Boat Design Challenge",
                "type": "lesson",
                "class_names": [str(teaching_class.pk)],
                "description": "A lesson",
                "lesson_plan": lesson_plan,
                "image": image,
            },
        )

        self.assertEqual(response.status_code, 201)
        evidence = Evidence.objects.get()
        self.assertEqual(evidence.owner, user)
        self.assertTrue(evidence.academic_year.is_active)
        self.assertEqual(list(evidence.classes.values_list("name", flat=True)), ["Computer Discoveries"])
        self.assertEqual(evidence.title, "Foil Boat Design Challenge")
        self.assertTrue(evidence.lesson_plan.name.endswith("lesson-plan.pdf"))
        expected_standards = analyze_evidence.return_value[0]["standards_met"]
        self.assertEqual(evidence.relevant_standards, expected_standards)
        self.assertEqual(evidence.evidence_descriptions, [])
        self.assertEqual(EvidenceStandard.objects.filter(evidence=evidence).count(), 1)

    def test_portfolio_filters_evidence_by_academic_year(self):
        user = User.objects.create_user(username="maria", password="strong-password-123")
        UserProfile.objects.create(
            user=user,
            display_name="Maria Rivera",
            image=SimpleUploadedFile("maria.gif", GIF_BYTES, content_type="image/gif"),
        )
        current_year = AcademicYear.objects.get(is_active=True)
        prior_year = AcademicYear.objects.create(name="2025-2026")
        Evidence.objects.create(
            owner=user,
            academic_year=current_year,
            title="Current Year Lab",
            type="lab",
            description="Current evidence.",
            lesson_plan="plans/current.pdf",
            images="images/current.png",
        )
        Evidence.objects.create(
            owner=user,
            academic_year=prior_year,
            title="Prior Year Lab",
            type="lab",
            description="Prior evidence.",
            lesson_plan="plans/prior.pdf",
            images="images/prior.png",
        )

        response = self.client.get(f"/app/portfolio/maria/?year={prior_year.pk}")

        self.assertContains(response, "2025-2026 evidence")
        self.assertContains(response, "Prior Year Lab")
        self.assertNotContains(response, "Current Year Lab")

    def test_standards_view_groups_evidence_by_type(self):
        lesson = Evidence.objects.create(
            title="Foil Boat Design Challenge",
            type="lab",
            description="A collaborative engineering lesson.",
            lesson_plan="plans/lesson.pdf",
            images="images/lesson.png",
        )
        EvidenceStandard.objects.create(
            evidence=lesson,
            standard_number="STANDARD 4",
            standard_title="Teachers Facilitate Learning for Their Students",
            focus_area_or_element="Teachers use varied instructional methods.",
            how_the_lesson_meets_the_standard="Students test and improve a design.",
            confidence_score=0.9,
        )

        response = self.client.get("/app/standards/")

        self.assertContains(response, "STANDARD 4")
        self.assertContains(response, "Lab")
        self.assertContains(response, "Foil Boat Design Challenge")
        self.assertContains(response, "Open Lab details")
        self.assertNotContains(response, "Students test and improve a design.")

    def test_evidence_detail_view_shows_title_and_image(self):
        evidence = Evidence.objects.create(
            title="Foil Boat Design Challenge",
            type="lab",
            description="A collaborative engineering lesson.",
            lesson_plan="plans/lesson.pdf",
            images="images/lesson.png",
        )

        response = self.client.get(f"/app/evidence/{evidence.pk}/")

        self.assertContains(response, "Foil Boat Design Challenge")
        self.assertContains(response, ">Lab<")
        self.assertContains(response, "images/lesson.png")

    def test_confidence_score_is_only_visible_to_evidence_owner(self):
        owner = User.objects.create_user(username="maria", password="strong-password-123")
        evidence = Evidence.objects.create(
            owner=owner,
            academic_year=AcademicYear.objects.get(is_active=True),
            title="Foil Boat Design Challenge",
            type="lab",
            description="A collaborative engineering lesson.",
            lesson_plan="plans/lesson.pdf",
            images="images/lesson.png",
        )
        EvidenceStandard.objects.create(
            evidence=evidence,
            standard_number="STANDARD 4",
            standard_title="Teachers Facilitate Learning for Their Students",
            focus_area_or_element="Teachers use varied instructional methods.",
            how_the_lesson_meets_the_standard="Students test and improve a design.",
            confidence_score=0.9,
        )

        public_response = self.client.get(f"/app/evidence/{evidence.pk}/")
        self.client.force_login(owner)
        owner_response = self.client.get(f"/app/evidence/{evidence.pk}/")

        self.assertNotContains(public_response, "Confidence 90%")
        self.assertContains(owner_response, "Confidence 90%")

    def test_owner_can_delete_evidence(self):
        user = User.objects.create_user(username="maria", password="strong-password-123")
        academic_year = AcademicYear.objects.get(is_active=True)
        evidence = Evidence.objects.create(
            owner=user,
            academic_year=academic_year,
            title="Foil Boat Design Challenge",
            type="lab",
            description="A collaborative engineering lesson.",
            lesson_plan="plans/lesson.pdf",
            images="images/lesson.png",
        )
        self.client.force_login(user)

        response = self.client.post(f"/app/evidence/{evidence.pk}/delete/")

        self.assertRedirects(
            response,
            f"/app/portfolio/maria/?year={academic_year.pk}",
            fetch_redirect_response=False,
        )
        self.assertFalse(Evidence.objects.filter(pk=evidence.pk).exists())

    def test_user_cannot_delete_another_users_evidence(self):
        owner = User.objects.create_user(username="maria", password="strong-password-123")
        other_user = User.objects.create_user(username="andre", password="strong-password-123")
        evidence = Evidence.objects.create(
            owner=owner,
            academic_year=AcademicYear.objects.get(is_active=True),
            title="Foil Boat Design Challenge",
            type="lab",
            description="A collaborative engineering lesson.",
            lesson_plan="plans/lesson.pdf",
            images="images/lesson.png",
        )
        self.client.force_login(other_user)

        response = self.client.post(f"/app/evidence/{evidence.pk}/delete/")

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Evidence.objects.filter(pk=evidence.pk).exists())


class WebhookResponseTests(TestCase):
    def test_extracts_standards_from_n8n_response_array(self):
        standard = {
            "standard_number": "STANDARD 4",
            "standard_title": "Teachers Facilitate Learning for Their Students",
            "focus_area_or_element": "Teachers use varied instructional methods.",
            "how_the_lesson_meets_the_standard": "The lesson includes collaborative planning and testing.",
            "confidence_score": 0.9,
        }

        self.assertEqual(extract_standards_met([{"standards_met": [standard]}]), [standard])


class WebhookRequestTests(TestCase):
    def test_attaches_image_and_lesson_plan_as_multipart_binary_fields(self):
        image_bytes = b"original image bytes"
        lesson_plan_bytes = b"original lesson plan bytes"
        evidence = Evidence(
            id=42,
            type="lesson",
            description="A lesson artifact",
            images=SimpleUploadedFile("artifact.png", image_bytes, content_type="image/png"),
            lesson_plan=SimpleUploadedFile(
                "lesson-plan.pdf",
                lesson_plan_bytes,
                content_type="application/pdf",
            ),
        )

        request = _build_multipart_request("https://example.test/webhook", evidence)

        self.assertIn("multipart/form-data", request.get_header("Content-type"))
        self.assertIn(b'name="image"; filename="artifact.png"', request.data)
        self.assertIn(b"Content-Type: image/png", request.data)
        self.assertIn(image_bytes, request.data)
        self.assertIn(b'name="lesson_plan"; filename="lesson-plan.pdf"', request.data)
        self.assertIn(b"Content-Type: application/pdf", request.data)
        self.assertIn(lesson_plan_bytes, request.data)
        self.assertNotIn(b"b3JpZ2luYWwgaW1hZ2UgYnl0ZXM=", request.data)
