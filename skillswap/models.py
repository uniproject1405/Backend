import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class SkillSwapEntry(models.Model):
    public_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='skillswap_entries'
    )

    skill_name = models.CharField(max_length=100)

    title = models.CharField(max_length=150)

    description = models.TextField(
        blank=True,
        default=''
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                'user',
                Lower('skill_name'),
                Lower('title'),
                name='unique_user_skillswap_entry_ci'
            )
        ]

    def __str__(self):
        return f'{self.user} - {self.skill_name}: {self.title}'
