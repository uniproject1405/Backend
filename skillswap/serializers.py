from rest_framework import serializers
from .models import SkillSwapEntry
from users.models import Profile


class SkillSwapEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = SkillSwapEntry
        fields = [
            'public_id',
            'skill_name',
            'entry_type',
            'title',
            'description',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['public_id', 'created_at', 'updated_at']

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
        entry_type = attrs.get(
            'entry_type',
            getattr(self.instance, 'entry_type', '')
        )
        title = attrs.get(
            'title',
            getattr(self.instance, 'title', '')
        )

        queryset = SkillSwapEntry.objects.filter(
            user=user,
            skill_name__iexact=skill_name,
            entry_type=entry_type,
            title__iexact=title,
        )

        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)

        if queryset.exists():
            raise serializers.ValidationError(
                "You already have an entry with this skill and title."
            )

        return attrs

class PublicSkillSwapOfferSerializer(serializers.ModelSerializer):
    class Meta:
        model = SkillSwapEntry
        fields = [
            'public_id',
            'skill_name',
            'title',
            'description',
        ]


class SkillSwapPersonSerializer(serializers.ModelSerializer):
    username = serializers.CharField(
        source='user.username',
        read_only=True
    )

    skills = serializers.SerializerMethodField()
    offers = serializers.SerializerMethodField()

    avatar = serializers.ImageField(read_only=True)

    class Meta:
        model = Profile
        fields = [
            'public_id',
            'username',
            'name',
            'bio',
            'job_title',
            'skills',
            'avatar',
            'open_to_mentoring',
            'offers',
        ]

    def get_skills(self, obj):
        return list(
            obj.skills.values_list('name', flat=True)
        )

    def get_offers(self, obj):
        entries = getattr(
            obj.user,
            'active_skillswap_offers',
            None
        )

        if entries is None:
            entries = obj.user.skillswap_entries.filter(
                entry_type=SkillSwapEntry.EntryType.OFFER,
                is_active=True
            )

        return PublicSkillSwapOfferSerializer(
            entries,
            many=True
        ).data
