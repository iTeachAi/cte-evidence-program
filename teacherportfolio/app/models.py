from django.conf import settings
from django.db import models


EVIDENCE_TYPE_DESCRIPTIONS = {
    "lesson": "A lesson plan or teacher-led instructional sequence.",
    "activity": "A classroom activity that shows student engagement or practice.",
    "lab": "A lab, experiment, or hands-on investigation.",
    "project": "A longer-form student project or performance task.",
    "assignment": "An assignment, task sheet, or student work artifact.",
    "assessment": "A formative or summative assessment artifact.",
    "communication": "A communication artifact such as a family update, message, or newsletter.",
}


class Evidence(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="evidence_items",
    )
    academic_year = models.ForeignKey(
        "AcademicYear",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="evidence_items",
    )
    title = models.CharField(max_length=255)
    type = models.CharField(
        max_length=20,
        choices=[(key, key.title()) for key in EVIDENCE_TYPE_DESCRIPTIONS],
    )
    classes = models.ManyToManyField("TeachingClass", related_name="evidence_items", blank=True)
    description = models.TextField()
    lesson_plan = models.FileField()
    images = models.ImageField(upload_to="images")
    relevant_standards = models.JSONField(default=list, blank=True)
    evidence_descriptions = models.JSONField(default=list, blank=True)
    webhook_response = models.JSONField(default=dict, blank=True)
    webhook_error = models.TextField(blank=True)
    webhook_processed_at = models.DateTimeField(null=True, blank=True)

    @property
    def type_description(self):
        return EVIDENCE_TYPE_DESCRIPTIONS[self.type]


class AcademicYear(models.Model):
    """A non-destructive archive boundary for each school year."""

    name = models.CharField(max_length=20, unique=True)
    is_active = models.BooleanField(default=False)

    class Meta:
        ordering = ["-name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.is_active:
            AcademicYear.objects.exclude(pk=self.pk).filter(is_active=True).update(is_active=False)
        super().save(*args, **kwargs)


class UserProfile(models.Model):
    """Public portfolio information required for each registered CTE user."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    display_name = models.CharField(max_length=100)
    image = models.ImageField(upload_to="profiles")

    def __str__(self):
        return self.display_name


class TeachingClass(models.Model):
    """A course or class displayed on an educator's public profile."""

    profile = models.ForeignKey(
        UserProfile,
        on_delete=models.CASCADE,
        related_name="teaching_classes",
    )
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["profile", "name"], name="unique_profile_class"),
        ]

    def __str__(self):
        return self.name


class EvidenceStandard(models.Model):
    """A single standards-analysis result for one piece of evidence."""

    evidence = models.ForeignKey(
        Evidence,
        on_delete=models.CASCADE,
        related_name="standard_results",
    )
    standard_number = models.CharField(max_length=50)
    standard_title = models.CharField(max_length=255)
    focus_area_or_element = models.TextField()
    how_the_lesson_meets_the_standard = models.TextField()
    confidence_score = models.FloatField()

    class Meta:
        ordering = ["standard_number", "standard_title", "focus_area_or_element"]

    @property
    def confidence_percent(self):
        return round(self.confidence_score * 100)
