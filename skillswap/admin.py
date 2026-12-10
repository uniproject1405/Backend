from django.contrib import admin

from .models import SkillSwapEntry


@admin.register(SkillSwapEntry)
class SkillSwapEntryAdmin(admin.ModelAdmin):
    list_display = (
        'public_id',
        'skill_name',
        'title',
        'user',
        'is_active',
        'created_at',
    )

    list_filter = (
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
    list_select_related = ('user',)