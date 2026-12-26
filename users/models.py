import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class ProfileSkill(models.Model):
    name = models.CharField(
        max_length=100,
        verbose_name="Profile Skill Name"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="unique_profile_skill_name_ci"
            )
        ]

    def __str__(self):
        return self.name


class MentoringSkill(models.Model):
    name = models.CharField(
        max_length=100,
        verbose_name="Mentoring Skill Name"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="unique_mentoring_skill_name_ci"
            )
        ]

    def __str__(self):
        return self.name


class Profile(models.Model):
    public_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile"
    )

    name = models.CharField(max_length=100)

    bio = models.TextField(
        max_length=300,
        blank=True
    )

    job_title = models.CharField(
        max_length=100,
    )

    skills = models.ManyToManyField(
        ProfileSkill,
        related_name="profiles",
        blank=True
    )

    skills_description = models.TextField(
        max_length=1000,
        blank=True,
        default=''
    )

    avatar = models.ImageField(
        upload_to="avatars/",
        blank=True,
        null=True
    )

    contact_links = models.JSONField(
        default=dict,
        blank=True
    )

    open_to_collaboration = models.BooleanField(default=False)

    collaboration_description = models.TextField(
        max_length=500,
        blank=True
    )

    open_to_mentoring = models.BooleanField(default=False)

    mentoring_skills = models.ManyToManyField(
        MentoringSkill,
        related_name="mentors",
        blank=True
    )

    additional_information = models.TextField(
        max_length=1000,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Profile"
        verbose_name_plural = "Profiles"
        ordering = ['-created_at']

    def __str__(self):
        return self.name or self.user.username

    @property
    def display_name(self):
        return self.name or self.user.username


class GoogleProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="google_profile",
    )

    google_id = models.CharField(
        max_length=255,
        unique=True,
        db_index=True
    )

    picture = models.URLField(
        max_length=500,
        blank=True
    )

    initial_username = models.CharField(
        max_length=150,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Google Profile"
        verbose_name_plural = "Google Profiles"

    def __str__(self):
        return f"{self.user.username} ({self.google_id})"
