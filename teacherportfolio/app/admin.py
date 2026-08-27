from django.contrib import admin

from .models import AcademicYear, Evidence, EvidenceStandard, TeachingClass, UserProfile

admin.site.register(AcademicYear)
admin.site.register(Evidence)
admin.site.register(EvidenceStandard)
admin.site.register(TeachingClass)
admin.site.register(UserProfile)
