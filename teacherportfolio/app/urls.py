from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from .views import (
    EvidenceCreateView,
    EvidenceDeleteView,
    EvidenceDetailView,
    HomeView,
    MyEvidenceView,
    MyClassesView,
    RegistrationView,
    StandardsView,
    UserPortfolioView,
)

urlpatterns = [
    path("", HomeView.as_view(), name="home"),
    path("register/", RegistrationView.as_view(), name="register"),
    path("login/", LoginView.as_view(template_name="app/login.html"), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("portfolio/<str:username>/", UserPortfolioView.as_view(), name="portfolio"),
    path("my-evidence/", MyEvidenceView.as_view(), name="my-evidence"),
    path("my-classes/", MyClassesView.as_view(), name="my-classes"),
    path("evidence/", EvidenceCreateView.as_view(), name="evidence-create"),
    path("evidence/<int:pk>/delete/", EvidenceDeleteView.as_view(), name="evidence-delete"),
    path("evidence/<int:pk>/", EvidenceDetailView.as_view(), name="evidence-detail"),
    path("standards/", StandardsView.as_view(), name="standards"),
]
