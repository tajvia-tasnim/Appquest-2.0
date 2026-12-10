from django import forms
from django.contrib import admin

from .models import University, Unit, EligibilityRule, Circular


@admin.register(University)
class UniversityAdmin(admin.ModelAdmin):
    list_display = ("short_name", "full_name", "type", "status", "display_order")
    list_filter = ("status", "type")
    search_fields = ("short_name", "full_name")


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ("name", "university", "session_year", "fee_bdt", "application_end", "exam_date")
    list_filter = ("session_year", "university")
    search_fields = ("name",)


@admin.register(EligibilityRule)
class EligibilityRuleAdmin(admin.ModelAdmin):
    list_display = ("unit", "group_name", "min_ssc", "min_hsc", "min_combined")
    list_filter = ("group_name",)


MAX_PDF_BYTES = 8 * 1024 * 1024  # 8 MB per circular


class CircularForm(forms.ModelForm):
    file = forms.FileField(label="PDF file", required=False, help_text="Choose the circular PDF (max 8 MB). Leave empty when editing to keep the current file.")

    class Meta:
        model = Circular
        fields = ["university", "session_year", "title"]

    def clean_file(self):
        f = self.cleaned_data.get("file")
        if not f:
            if not self.instance.pk:
                raise forms.ValidationError("Choose a PDF file.")
            return f
        if f.size > MAX_PDF_BYTES:
            raise forms.ValidationError("This file is larger than 8 MB. Compress it first.")
        head = f.read(5)
        f.seek(0)
        if head != b"%PDF-":
            raise forms.ValidationError("This is not a PDF file.")
        return f

    def save(self, commit=True):
        obj = super().save(commit=False)
        f = self.cleaned_data.get("file")
        if f:
            data = f.read()
            obj.pdf = data
            obj.filename = f.name[:200]
            obj.size_bytes = len(data)
        if commit:
            obj.save()
        return obj


@admin.register(Circular)
class CircularAdmin(admin.ModelAdmin):
    form = CircularForm
    list_display = ("university", "session_year", "title", "filename", "size_kb", "uploaded_at")
    list_filter = ("session_year",)
    ordering = ("university", "-session_year", "title")

    def get_queryset(self, request):
        return super().get_queryset(request).defer("pdf")  # never load the big file just to show the list

    @admin.display(description="Size (KB)")
    def size_kb(self, obj):
        return max(1, round(obj.size_bytes / 1024))