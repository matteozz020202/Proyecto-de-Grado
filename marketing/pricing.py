"""Selección de promociones; el precio y el abono se calculan en reservations.services."""
from django.db.models import Q, Case, When, IntegerField
from .models import Promotion


def applicable_promotion(court, day, start, end):
    candidates = Promotion.objects.filter(venue_id=court.venue_id, is_active=True,
        start_date__lte=day, end_date__gte=day, start_time__lte=start, end_time__gte=end
    ).filter(Q(court_id=court.pk) | Q(court__isnull=True)).annotate(
        scope_priority=Case(When(court_id=court.pk, then=0), default=1, output_field=IntegerField())
    ).order_by('scope_priority', 'pk')
    return next((promotion for promotion in candidates if day.isoweekday() in promotion.days_of_week), None)
