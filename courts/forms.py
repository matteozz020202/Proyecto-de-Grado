from django import forms
from decimal import Decimal

from .models import Court, CourtSchedule, Venue


class ImageAdminForm(forms.ModelForm):
    remove_image=forms.BooleanField(required=False,label="Eliminar imagen actual")

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._original_image=self.instance.image.name if self.instance.pk and self.instance.image else ""

    def clean_image(self):
        image=self.cleaned_data.get("image")
        upload=self.files.get("image")
        if upload:
            if upload.size>4*1024*1024:
                raise forms.ValidationError("La imagen no puede superar los 4 MB.")
            if upload.content_type not in {"image/jpeg","image/png","image/webp"}:
                raise forms.ValidationError("Solo se permiten imágenes JPG, PNG o WebP.")
        return image

    def clean(self):
        cleaned=super().clean()
        if cleaned.get("remove_image") and self.files.get("image"):
            raise forms.ValidationError("Elige entre cambiar la imagen o eliminar la actual.")
        return cleaned

    def save(self,commit=True):
        instance=super().save(commit=False)
        remove=self.cleaned_data.get("remove_image")
        new_image=bool(self.files.get("image"))

        if remove:
            instance.image=None

        if commit:
            instance.save()
            self._save_m2m()

            if self._original_image and (remove or new_image):
                current=instance.image.name if instance.image else ""
                if current!=self._original_image:
                    self._meta.model._meta.get_field("image").storage.delete(self._original_image)

        return instance


class VenueForm(ImageAdminForm):
    def __init__(self, data=None, *args, **kwargs):
        if data is not None and "deposit_percentage" not in data:
            data = data.copy()
            instance = kwargs.get("instance")
            data["deposit_percentage"] = instance.deposit_percentage if instance is not None else Venue._meta.get_field("deposit_percentage").get_default()
        super().__init__(data, *args, **kwargs)

    class Meta:
        model=Venue
        fields=["venue_name","city","address","image","deposit_percentage"]
        labels={
            "venue_name":"Nombre del establecimiento",
            "city":"Ciudad",
            "address":"Dirección",
            "image":"Cambiar imagen"
        }
        widgets={
            "deposit_percentage":forms.NumberInput(attrs={"class":"form-control","min":"1","max":"100","step":"0.01","inputmode":"decimal"}),
            "venue_name":forms.TextInput(attrs={"class":"form-control","placeholder":"Nombre del establecimiento"}),
            "city":forms.TextInput(attrs={"class":"form-control","placeholder":"Ciudad"}),
            "address":forms.TextInput(attrs={"class":"form-control","placeholder":"Dirección"}),
            "image":forms.FileInput(attrs={"class":"image-file-input","accept":"image/jpeg,image/png,image/webp"})
        }


class CourtForm(ImageAdminForm):
    class Meta:
        model=Court
        fields=["court_name","price_per_hour","description","image"]
        labels={
            "court_name":"Nombre de la cancha",
            "price_per_hour":"Precio por hora",
            "description":"Descripción",
            "image":"Cambiar imagen"
        }
        widgets={
            "court_name":forms.TextInput(attrs={"class":"form-control","placeholder":"Nombre de la cancha"}),
            "price_per_hour":forms.NumberInput(attrs={"class":"form-control","min":"0","step":"1000"}),
            "description":forms.Textarea(attrs={"class":"form-control","rows":4,"placeholder":"Descripción de la cancha"}),
            "image":forms.FileInput(attrs={"class":"image-file-input","accept":"image/jpeg,image/png,image/webp"})
        }

    def clean_price_per_hour(self):
        price = self.cleaned_data["price_per_hour"]
        if price <= Decimal("0"):
            raise forms.ValidationError("El precio por hora debe ser mayor que cero.")
        return price


class CourtScheduleForm(forms.ModelForm):
    class Meta:
        model = CourtSchedule
        fields = ["day_of_week", "start_time", "end_time", "slot_duration_minutes", "is_active"]
        labels = {"day_of_week": "Día de la semana", "start_time": "Hora de inicio", "end_time": "Hora de finalización", "slot_duration_minutes": "Duración de cada turno (minutos)", "is_active": "Horario activo"}
        widgets = {"day_of_week": forms.Select(attrs={"class": "form-select"}), "start_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}), "end_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}), "slot_duration_minutes": forms.NumberInput(attrs={"class": "form-control", "min": "1", "max": "1440"}), "is_active": forms.CheckboxInput()}

    def __init__(self, *args, court=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.court = court or getattr(self.instance, "court", None)

    def clean(self):
        cleaned = super().clean()
        day, start, end = cleaned.get("day_of_week"), cleaned.get("start_time"), cleaned.get("end_time")
        duration = cleaned.get("slot_duration_minutes")
        if duration and duration > 1440:
            self.add_error("slot_duration_minutes", "La duración no puede superar 1440 minutos.")
        if start and end and start >= end:
            self.add_error("end_time", "La hora de finalización debe ser posterior a la hora de inicio.")
        if self.court and day and start and end and start < end:
            conflicts = CourtSchedule.objects.filter(court=self.court, day_of_week=day, start_time__lt=end, end_time__gt=start)
            if self.instance.pk:
                conflicts = conflicts.exclude(pk=self.instance.pk)
            if conflicts.exists():
                raise forms.ValidationError("El horario se duplica o se superpone con otro bloque de este día.")
        return cleaned
