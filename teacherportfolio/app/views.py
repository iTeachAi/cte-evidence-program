from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, FormView, TemplateView

from .forms import ClassNamesForm, RegistrationForm
from .models import (
    AcademicYear,
    EVIDENCE_TYPE_DESCRIPTIONS,
    Evidence,
    EvidenceStandard,
    TeachingClass,
    UserProfile,
)
from .services import analyze_evidence, extract_standards_met


class HomeView(TemplateView):
    template_name = "app/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        years, selected_year = _year_selection(self.request)
        profile_count_filter = Q()
        if selected_year:
            profile_count_filter = Q(user__evidence_items__academic_year=selected_year)
        context["profiles"] = (
            UserProfile.objects.select_related("user").prefetch_related("teaching_classes")
            .annotate(evidence_count=Count("user__evidence_items", filter=profile_count_filter))
            .order_by("display_name")
        )
        context["years"] = years
        context["selected_year"] = selected_year
        return context


class RegistrationView(FormView):
    template_name = "app/register.html"
    form_class = RegistrationForm

    def form_valid(self, form):
        user = form.save()
        profile = UserProfile.objects.create(
            user=user,
            display_name=form.cleaned_data["display_name"],
            image=form.cleaned_data["profile_image"],
        )
        _replace_teaching_classes(profile, form.cleaned_data["class_names"])
        login(self.request, user)
        return redirect("portfolio", username=user.username)


class UserPortfolioView(DetailView):
    template_name = "app/portfolio.html"
    context_object_name = "profile"

    def get_queryset(self):
        return UserProfile.objects.select_related("user").prefetch_related("teaching_classes")

    def get_object(self, queryset=None):
        return get_object_or_404(self.get_queryset(), user__username=self.kwargs["username"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        years, selected_year = _year_selection(self.request)
        evidence_items = Evidence.objects.filter(owner=self.object.user)
        if selected_year:
            evidence_items = evidence_items.filter(academic_year=selected_year)
        context["evidence_items"] = evidence_items.order_by("-pk")
        context["is_owner"] = self.request.user == self.object.user
        context["years"] = years
        context["selected_year"] = selected_year
        return context


class MyClassesView(LoginRequiredMixin, FormView):
    template_name = "app/class_names.html"
    form_class = ClassNamesForm

    def get_profile(self):
        return get_object_or_404(UserProfile, user=self.request.user)

    def get_initial(self):
        return {
            "class_names": "\n".join(
                self.get_profile().teaching_classes.values_list("name", flat=True)
            )
        }

    def form_valid(self, form):
        profile = self.get_profile()
        _replace_teaching_classes(profile, form.cleaned_data["class_names"])
        return redirect("portfolio", username=self.request.user.username)


class MyEvidenceView(LoginRequiredMixin, TemplateView):
    template_name = "app/evidence_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["evidence_types"] = EVIDENCE_TYPE_DESCRIPTIONS.items()
        context["active_year"] = AcademicYear.objects.filter(is_active=True).first()
        context["teaching_classes"] = TeachingClass.objects.filter(profile__user=self.request.user)
        return context


class StandardsView(TemplateView):
    template_name = "app/standards.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        standards = {}
        results = EvidenceStandard.objects.select_related("evidence")

        for result in results:
            standard_key = (result.standard_number, result.standard_title)
            standard = standards.setdefault(
                standard_key,
                {
                    "number": result.standard_number,
                    "title": result.standard_title,
                    "evidence_types": {},
                },
            )
            evidence_type = standard["evidence_types"].setdefault(
                result.evidence.type,
                {
                    "label": result.evidence.get_type_display(),
                    "lessons": {},
                },
            )
            lesson = evidence_type["lessons"].setdefault(
                result.evidence_id,
                {
                    "evidence": result.evidence,
                },
            )

        context["standard_groups"] = [
            {
                **standard,
                "evidence_types": [
                    {**evidence_type, "lessons": list(evidence_type["lessons"].values())}
                    for evidence_type in standard["evidence_types"].values()
                ],
            }
            for standard in standards.values()
        ]
        return context


class EvidenceDetailView(DetailView):
    model = Evidence
    template_name = "app/evidence_detail.html"
    context_object_name = "evidence"

    def get_queryset(self):
        return Evidence.objects.prefetch_related("standard_results", "classes")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_owner"] = bool(
            self.request.user.is_authenticated
            and self.object.owner_id == self.request.user.id
        )
        return context


class EvidenceDeleteView(LoginRequiredMixin, View):
    """Allow an evidence owner to remove an item and its related analysis."""

    def post(self, request, pk):
        evidence = get_object_or_404(Evidence, pk=pk)
        if evidence.owner_id != request.user.id:
            return HttpResponseForbidden("You cannot delete another user's evidence.")

        portfolio_url = reverse("portfolio", kwargs={"username": request.user.username})
        if evidence.academic_year_id:
            portfolio_url = f"{portfolio_url}?year={evidence.academic_year_id}"
        evidence.delete()
        return redirect(portfolio_url)


class EvidenceCreateView(LoginRequiredMixin, View):
    """Persist uploaded evidence, then request its standards analysis."""

    def post(self, request):
        evidence_type = request.POST.get("type")
        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip()
        lesson_plan = request.FILES.get("lesson_plan")
        image = request.FILES.get("image") or request.FILES.get("images")
        selected_class_ids = request.POST.getlist("class_names")
        teaching_classes = TeachingClass.objects.filter(
            profile__user=request.user,
            pk__in=selected_class_ids,
        )
        errors = {}

        if evidence_type not in EVIDENCE_TYPE_DESCRIPTIONS:
            errors["type"] = "Choose a valid evidence type."
        if not title:
            errors["title"] = "A title is required."
        if not description:
            errors["description"] = "A description is required."
        if not lesson_plan:
            errors["lesson_plan"] = "A lesson plan is required."
        if not image:
            errors["image"] = "An image is required."
        if not selected_class_ids or teaching_classes.count() != len(set(selected_class_ids)):
            errors["class_names"] = "Choose at least one of your classes."
        active_year = AcademicYear.objects.filter(is_active=True).first()
        if not active_year:
            errors["academic_year"] = "No active academic year is configured."
        if errors:
            return JsonResponse({"errors": errors}, status=400)

        evidence = Evidence.objects.create(
            owner=request.user,
            academic_year=active_year,
            title=title,
            type=evidence_type,
            description=description,
            lesson_plan=lesson_plan,
            images=image,
        )
        evidence.classes.set(teaching_classes)

        try:
            webhook_response = analyze_evidence(evidence)
            standards_met = extract_standards_met(webhook_response)
        except ValueError as error:
            evidence.webhook_error = str(error)
            evidence.webhook_processed_at = timezone.now()
            evidence.save(update_fields=["webhook_error", "webhook_processed_at"])
            return JsonResponse(
                {"evidence_id": evidence.pk, "error": evidence.webhook_error},
                status=502,
            )

        with transaction.atomic():
            evidence.relevant_standards = standards_met
            evidence.evidence_descriptions = []
            evidence.webhook_response = webhook_response
            evidence.webhook_error = ""
            evidence.webhook_processed_at = timezone.now()
            evidence.save(
                update_fields=[
                    "relevant_standards",
                    "evidence_descriptions",
                    "webhook_response",
                    "webhook_error",
                    "webhook_processed_at",
                ]
            )
            EvidenceStandard.objects.filter(evidence=evidence).delete()
            EvidenceStandard.objects.bulk_create(
                [EvidenceStandard(evidence=evidence, **standard) for standard in standards_met]
            )
        return JsonResponse(
            {
                "evidence_id": evidence.pk,
                "standards_met": evidence.relevant_standards,
            },
            status=201,
        )


def _year_selection(request):
    years = AcademicYear.objects.all()
    selected_year = None
    year_id = request.GET.get("year")
    if year_id:
        selected_year = years.filter(pk=year_id).first()
    if selected_year is None:
        selected_year = years.filter(is_active=True).first()
    return years, selected_year


def _replace_teaching_classes(profile, raw_class_names):
    class_names = {
        name.strip()
        for value in raw_class_names.splitlines()
        for name in value.split(",")
        if name.strip()
    }
    profile.teaching_classes.all().delete()
    TeachingClass.objects.bulk_create(
        [TeachingClass(profile=profile, name=name) for name in sorted(class_names)]
    )
