from rest_framework import serializers

from users.models import Profile
from .models import SkillSwapEntry


class SkillSwapEntrySerializer(serializers.ModelSerializer):

    class Meta:
        model = SkillSwapEntry
        fields = [
            'public_id',
            'skill_name',
            'title',
            'description',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'public_id',
            'created_at',
            'updated_at',
        ]

    def validate_skill_name(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Skill name cannot be empty."
            )

        return value

    def validate_title(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Title cannot be empty."
            )

        return value

    def validate(self, attrs):
        user = self.context['request'].user

        skill_name = attrs.get(
            'skill_name',
            getattr(self.instance, 'skill_name', '')
        )

        title = attrs.get(
            'title',
            getattr(self.instance, 'title', '')
        )

        queryset = SkillSwapEntry.objects.filter(
            user=user,
            skill_name__iexact=skill_name,
            title__iexact=title,
        )

        if self.instance:
            queryset = queryset.exclude(
                pk=self.instance.pk
            )

        if queryset.exists():
            raise serializers.ValidationError(
                "You already have an entry with this skill and title."
            )

        return attrs


class SkillSwapPersonSerializer(serializers.Serializer):
    public_id = serializers.UUIDField(
        allow_null=True,
        read_only=True
    )

    username = serializers.CharField(read_only=True)

    name = serializers.CharField(
        allow_null=True,
        read_only=True
    )

    bio = serializers.CharField(
        allow_null=True,
        read_only=True
    )

    job_title = serializers.CharField(
        allow_null=True,
        read_only=True
    )

    types = serializers.ListField(
        child=serializers.ChoiceField(
            choices=['mentor', 'seeker']
        ),
        read_only=True
    )

    mentoring_skills = serializers.ListField(
        child=serializers.CharField(),
        read_only=True
    )

    learning_needs = serializers.ListField(
        child=serializers.DictField(),
        read_only=True
    )

    avatar = serializers.CharField(
        allow_null=True,
        read_only=True
    )

    open_to_mentoring = serializers.BooleanField(
        read_only=True
    )

    additional_information = serializers.CharField(
        allow_null=True,
        read_only=True
    )
