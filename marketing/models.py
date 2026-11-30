from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models, transaction
from django.db.models import Q, F
from django.utils import timezone
from courts.models import Venue, Court


def validate_weekdays(value):
    if (not isinstance(value, list) or not value or
        any(type(day) is not int or not 1 <= day <= 7 for day in value) or len(set(value)) != len(value)):
        raise ValidationError('Selecciona días válidos de lunes a domingo, sin duplicados.')


class Promotion(models.Model):
    venue = models.ForeignKey(Venue, on_delete=models.PROTECT, related_name='promotions', verbose_name='Establecimiento')
    court = models.ForeignKey(Court, null=True, blank=True, on_delete=models.PROTECT, related_name='promotions', verbose_name='Cancha')
    name = models.CharField('Nombre', max_length=150)
    description = models.TextField('Descripción', blank=True)
    start_date = models.DateField('Desde')
    end_date = models.DateField('Hasta')
    start_time = models.TimeField('Hora inicial')
    end_time = models.TimeField('Hora final')
    days_of_week = models.JSONField('Días de la semana', validators=[validate_weekdays])
    discount_percentage = models.DecimalField('Descuento (%)', max_digits=5, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('99.99'))])
    is_active = models.BooleanField('Activa', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [
            models.CheckConstraint(condition=Q(discount_percentage__gt=0, discount_percentage__lt=100), name='promotion_percentage_bounds'),
            models.CheckConstraint(condition=Q(start_date__lte=F('end_date')), name='promotion_date_order'),
            models.CheckConstraint(condition=Q(start_time__lt=F('end_time')), name='promotion_time_order'),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        errors = {}
        if self.court_id and self.venue_id and self.court.venue_id != self.venue_id:
            errors['court'] = 'La cancha debe pertenecer al establecimiento seleccionado.'
        if self.start_date and self.end_date and self.start_date > self.end_date:
            errors['end_date'] = 'La fecha final debe ser igual o posterior a la inicial.'
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            errors['end_time'] = 'La hora final debe ser posterior a la inicial.'
        if self.pk and self.venue_id and self.posts.exclude(venue_id=self.venue_id).exists():
            errors['venue'] = 'No puedes mover una promoción vinculada a publicaciones de otro establecimiento.'
        if errors:
            raise ValidationError(errors)
        try:
            validate_weekdays(self.days_of_week)
        except ValidationError:
            return  # El validador del campo informa el error.
        if not self.is_active or not all((self.venue_id, self.start_date, self.end_date, self.start_time, self.end_time)):
            return
        others = Promotion.objects.filter(venue_id=self.venue_id, court_id=self.court_id, is_active=True,
            start_date__lte=self.end_date, end_date__gte=self.start_date,
            start_time__lt=self.end_time, end_time__gt=self.start_time).exclude(pk=self.pk)
        for other in others:
            first, last = max(self.start_date, other.start_date), min(self.end_date, other.end_date)
            common = set(self.days_of_week) & set(other.days_of_week)
            if any((first + timedelta(days=n)).isoweekday() in common for n in range(min(7, (last-first).days+1))):
                raise ValidationError('Ya existe una promoción activa superpuesta en este alcance, día y horario.')

    def save(self, *args, **kwargs):
        # Serializa altas, ediciones y activaciones del mismo establecimiento.
        # La creación de reservas ya bloquea Court + Venue en su servicio existente.
        with transaction.atomic():
            ids = {self.venue_id}
            if self.pk:
                ids.add(Promotion.objects.filter(pk=self.pk).values_list('venue_id', flat=True).first())
            list(Venue.objects.select_for_update().filter(pk__in=[pk for pk in ids if pk]).order_by('pk'))
            self.full_clean()
            return super().save(*args, **kwargs)

    @property
    def validity_label(self):
        today = timezone.localdate()
        return 'Inactiva' if not self.is_active else 'Programada' if today < self.start_date else 'Finalizada' if today > self.end_date else 'Vigente'


class PostQuerySet(models.QuerySet):
    def published(self, now=None):
        now = now or timezone.now()
        return self.filter(is_active=True, venue__is_active=True, publish_at__lte=now).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))


class Post(models.Model):
    class Type(models.TextChoices):
        PROMOTION = 'PROMOTION', 'Promoción'
        EVENT = 'EVENT', 'Evento'
        GENERAL = 'GENERAL', 'Novedad'

    venue = models.ForeignKey(Venue, on_delete=models.PROTECT, related_name='posts', verbose_name='Establecimiento')
    title = models.CharField('Título', max_length=180)
    description = models.TextField('Descripción')
    image = models.ImageField('Imagen', upload_to='posts/', null=True, blank=True)
    post_type = models.CharField('Tipo', max_length=12, choices=Type.choices, default=Type.GENERAL)
    promotion = models.ForeignKey(Promotion, on_delete=models.SET_NULL, null=True, blank=True, related_name='posts', verbose_name='Promoción vinculada')
    publish_at = models.DateTimeField('Publicar desde', default=timezone.now)
    expires_at = models.DateTimeField('Expiración', null=True, blank=True)
    is_active = models.BooleanField('Activo', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = ['-publish_at', '-pk']
        constraints = [models.CheckConstraint(condition=Q(expires_at__isnull=True) | Q(expires_at__gt=F('publish_at')), name='post_expiration_order')]

    def __str__(self):
        return self.title

    def clean(self):
        if self.promotion_id:
            if self.promotion.venue_id != self.venue_id:
                raise ValidationError({'promotion': 'La promoción debe pertenecer al mismo establecimiento.'})
            if self.post_type != self.Type.PROMOTION:
                raise ValidationError({'promotion': 'Solo las publicaciones de tipo Promoción pueden vincular descuentos.'})
        for field in ('publish_at', 'expires_at'):
            value = getattr(self, field)
            if value and timezone.is_naive(value):
                raise ValidationError({field: 'Utiliza una fecha con zona horaria.'})
        if self.publish_at and self.expires_at and self.expires_at <= self.publish_at:
            raise ValidationError({'expires_at': 'La expiración debe ser posterior a la publicación.'})

    def save(self, *args, **kwargs):
        with transaction.atomic():
            list(Venue.objects.select_for_update().filter(pk=self.venue_id))
            if self.promotion_id:
                self.promotion = Promotion.objects.get(pk=self.promotion_id)
            self.full_clean()
            return super().save(*args, **kwargs)

    @property
    def publication_label(self):
        now = timezone.now()
        return 'Inactiva' if not self.is_active else 'Programada' if self.publish_at > now else 'Expirada' if self.expires_at and self.expires_at <= now else 'Publicada'

    @property
    def destination_url(self):
        from django.urls import reverse
        if self.promotion_id and self.promotion.is_active and self.promotion.court_id and self.promotion.court.is_active:
            return reverse('courts:disponibilidad_cancha', args=[self.promotion.court_id])
        return reverse('courts:canchas_establecimiento', args=[self.venue_id])
