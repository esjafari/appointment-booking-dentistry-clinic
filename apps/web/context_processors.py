from apps.businesses.models import Business


def clinic_context(request):
    clinic = Business.objects.filter(status=Business.Status.APPROVED).first()
    return {"clinic": clinic}
