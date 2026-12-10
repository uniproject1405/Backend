from django.contrib import admin

from .models import SkillSwapEntry


@admin.register(SkillSwapEntry)
class SkillSwapEntryAdmin(admin.ModelAdmin):
    list_display = (
        'skill_name',
        'entry_type',
        'title',
        'user',
        'is_active',
        'created_at',
    )

    list_filter = (
        'entry_type',
        'is_active',
        'created_at',
    )

    search_fields = (
        'skill_name',
        'title',
        'description',
        'user__username',
        'user__email',
    )

    readonly_fields = (
        'public_id',
        'created_at',
        'updated_at',
    )

    ordering = ('-created_at',)
