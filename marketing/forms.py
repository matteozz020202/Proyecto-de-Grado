from django import forms
from courts.access import venues_for_user, courts_for_user
from courts.forms import ImageAdminForm
from courts.models import CourtSchedule
from .models import Promotion, Post


class ScopedFields:
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['venue'].queryset = venues_for_user(user) if user else self.fields['venue'].queryset.none()
        venue_id = self.data.get('venue') if self.is_bound else self.initial.get('venue', self.instance.venue_id)
        try:
            venue_id = int(venue_id) if venue_id else None
        except (TypeError, ValueError):
            venue_id = -1
        if 'court' in self.fields:
            allowed = courts_for_user(user) if user else self.fields['court'].queryset.none()
            self.fields['court'].queryset = allowed.filter(venue_id=venue_id) if venue_id else allowed.none()
            self.fields['court'].empty_label = 'Todas las canchas del establecimiento'
        if 'promotion' in self.fields:
            self.fields['promotion'].queryset = Promotion.objects.filter(venue__in=self.fields['venue'].queryset, venue_id=venue_id)
        for field in self.fields.values():
            if not isinstance(field.widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                field.widget.attrs['class'] = 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'


class PromotionForm(ScopedFields, forms.ModelForm):
    days_of_week = forms.TypedMultipleChoiceField(label='Días de la semana', coerce=int,
        choices=CourtSchedule.DAYS_OF_WEEK,
        widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Promotion
        fields = ['venue','court','name','description','start_date','end_date','start_time','end_time','days_of_week','discount_percentage','is_active']
        widgets = {**{name: forms.DateInput(format='%Y-%m-%d', attrs={'type':'date'}) for name in ('start_date','end_date')},
                   **{name: forms.TimeInput(format='%H:%M', attrs={'type':'time'}) for name in ('start_time','end_time')},
                   'description': forms.Textarea(attrs={'rows':3})}
        help_texts = {'court':'Déjala vacía para aplicar a todo el establecimiento. Las opciones se actualizan al elegir el establecimiento.',
                      'discount_percentage':'Mayor que 0 y menor que 100. Las promociones no se acumulan.'}


class PostForm(ScopedFields, ImageAdminForm):
    class Meta:
        model = Post
        fields = ['venue','title','description','image','post_type','promotion','publish_at','expires_at','is_active']
        widgets = {'description':forms.Textarea(attrs={'rows':5}),
                   'image':forms.FileInput(attrs={'accept':'image/jpeg,image/png,image/webp'}),
                   **{name:forms.DateTimeInput(format='%Y-%m-%dT%H:%M',attrs={'type':'datetime-local'}) for name in ('publish_at','expires_at')}}
        help_texts = {'promotion':'Opcional y solo para tipo Promoción. Un post sin vínculo no cambia precios.',
                      'publish_at':'Hora de Colombia (America/Bogota).', 'expires_at':'Opcional. Hora de Colombia (America/Bogota).'}
