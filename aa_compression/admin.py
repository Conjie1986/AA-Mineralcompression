from django.contrib import admin

from .models import EveType, Plan, TypeMaterial


class TypeMaterialInline(admin.TabularInline):
    model = TypeMaterial
    fk_name = "eve_type"
    extra = 0
    autocomplete_fields = ("material",)


@admin.register(EveType)
class EveTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "id", "is_compressed_ore", "enabled", "portion_size", "volume", "price", "price_updated")
    list_filter = ("is_compressed_ore", "enabled")
    list_editable = ("enabled",)
    search_fields = ("name", "id")
    inlines = (TypeMaterialInline,)
    actions = ("enable", "disable")

    @admin.action(description="Allow the planner to use these ores")
    def enable(self, request, queryset):
        queryset.update(enabled=True)

    @admin.action(description="Never suggest these ores")
    def disable(self, request, queryset):
        queryset.update(enabled=False)


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "updated")
    search_fields = ("name", "owner__username")
    readonly_fields = ("created", "updated")
