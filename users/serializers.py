import re

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from rest_framework import serializers

from .models import Profile, ProfileSkill, MentoringSkill

from django.templatetags.static import static

User = get_user_model()

class SkillNamesField(serializers.ListField):
    def to_representation(self, data):
        if hasattr(data, 'all'):
            data = data.all()

        return [skill.name for skill in data]

class UserSerializer(serializers.ModelSerializer):
    profile_public_id = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'profile_public_id',
            'email',
            'username',
        ]
        read_only_fields = fields

    def get_profile_public_id(self, obj):
        profile = getattr(obj, 'profile', None)

        if profile is None:
            return None

        return str(profile.public_id)


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(required=True, allow_blank=False)


class UserRegistrationSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)
    password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
        min_length=8,
    )
    username = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        min_length=3,
        max_length=21,
    )
    def validate_email(self, value):
        normalized_email = value.strip().lower()

        if User.objects.filter(email__iexact=normalized_email).exists():
            raise serializers.ValidationError(
                "A user with this email already exists."
            )

        return normalized_email

    def validate_username(self, value):
        username = value.strip()

        if username.startswith('@'):
            username = username[1:].strip()

        if len(username) < 3:
            raise serializers.ValidationError(
                "Username must contain at least 3 characters."
            )

        if len(username) > 20:
            raise serializers.ValidationError(
                "Username cannot exceed 20 characters."
            )

        if User.objects.filter(username__iexact=username).exists():
            raise serializers.ValidationError(
                "A user with this username already exists."
            )

        return username

    def create(self, validated_data):
        email = validated_data['email']
        password = validated_data['password']
        username = validated_data['username']

        if username.startswith('@'):
            username = username[1:].strip()

        user = User.objects.create_user(
            username=username,
            email=email,
            password=password
        )

        return user

class UserLoginSerializer(serializers.Serializer):
    email = serializers.EmailField(required=False)
    username = serializers.CharField(required=False, max_length=150)
    password = serializers.CharField(write_only=True, required=True, trim_whitespace=False, style={'input_type': 'password'})

    def validate(self, attrs):
        email = attrs.get('email')
        username = attrs.get('username')
        if bool(email) == bool(username):
            raise serializers.ValidationError("Provide either email or username.")
        users = User.objects.filter(email__iexact=email) if email else User.objects.filter(username__iexact=username)
        matches = list(users[:2])
        user = matches[0] if len(matches) == 1 else None
        if user is None or not user.check_password(attrs['password']) or not user.is_active:
            raise serializers.ValidationError("Invalid credentials.")
        attrs['user'] = user
        return attrs


class GoogleAuthSerializer(serializers.Serializer):
    id_token = serializers.CharField(required=False, allow_blank=False)
    access_token = serializers.CharField(required=False, allow_blank=False)
    code = serializers.CharField(required=False, allow_blank=False)
    redirect_uri = serializers.CharField(required=False, allow_blank=False)

    def validate(self, attrs):
        if not any([attrs.get('id_token'), attrs.get('access_token'), attrs.get('code')]):
            raise serializers.ValidationError(
                "Either id_token, access_token, or code must be provided."
            )
        return attrs

class DefaultAvatarField(serializers.ImageField):

    def to_representation(self, value):
        if not value:
            return None

        return super().to_representation(value)


class ProfileSerializer(serializers.ModelSerializer):
    public_id = serializers.UUIDField(read_only=True)

    username = serializers.CharField(
        source='user.username',
        required=False,
        allow_blank=False,
        trim_whitespace=True,
        min_length=3,
        max_length=21,
    )

    name = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        min_length=2,
        max_length=100,
    )

    job_title = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        min_length=2,
        max_length=100,
    )

    skills = SkillNamesField(
        child=serializers.CharField(
            max_length=100,
            trim_whitespace=True,
        ),
        required=False,
        allow_empty=False,
    )

    mentoring_skills = SkillNamesField(
        child=serializers.CharField(
            max_length=100,
            trim_whitespace=True
        ),
        required=False,
        max_length=20
    )

    add_mentoring_skills = serializers.ListField(
        child=serializers.CharField(
            max_length=100,
            trim_whitespace=True
        ),
        required=False,
        write_only=True
    )

    remove_mentoring_skills = serializers.ListField(
        child=serializers.CharField(
            max_length=100,
            trim_whitespace=True
        ),
        required=False,
        write_only=True
    )

    avatar = DefaultAvatarField(
        required=False,
        allow_null=True
    )

    def validate_username(self, value):
        value = value.strip()

        if value.startswith('@'):
            value = value[1:].strip()

        if len(value) < 3:
            raise serializers.ValidationError(
                "Username must contain at least 3 characters."
            )

        if len(value) > 20:
            raise serializers.ValidationError(
                "Username cannot exceed 20 characters."
            )

        existing_users = User.objects.filter(
            username__iexact=value
        )

        request = self.context.get("request")
        current_user_id = (
            self.instance.user_id
            if self.instance
            else getattr(getattr(request, "user", None), "pk", None)
        )
        if current_user_id is not None:
            existing_users = existing_users.exclude(pk=current_user_id)

        if existing_users.exists():
            raise serializers.ValidationError(
                "This username is already taken."
            )

        return value

    def validate_contact_links(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Contact links must be an object."
            )

        allowed_fields = {"email", "linkedin", "github"}

        unknown_fields = set(value.keys()) - allowed_fields

        if unknown_fields:
            raise serializers.ValidationError(
                "Only email, linkedin and github are allowed."
            )

        existing = {}
        if self.instance and isinstance(self.instance.contact_links, dict):
            existing = self.instance.contact_links.copy()

        result = {
            "email": "",
            "linkedin": "",
            "github": "",
        }

        result.update(existing)
        result.update(value)

        for field, link in result.items():
            if link is None:
                link = ""

            if not isinstance(link, str):
                raise serializers.ValidationError({
                    field: "This field must be a string."
                })

            link = link.strip()
            result[field] = link

            if not link:
                continue

            if field == "email":
                serializers.EmailField().run_validation(link)
            else:
                serializers.URLField().run_validation(link)

        return result


    def validate(self, attrs):
        # Validate profile skills
        skills = attrs.get('skills')

        if skills is None:
            if self.instance:
                skills = list(
                    self.instance.skills.values_list('name', flat=True)
                )
            else:
                skills = []

        if not skills:
            raise serializers.ValidationError({
                "skills": "At least one skill is required."
            })

        if len(skills) > 20:
            raise serializers.ValidationError({
                "skills": "You can have up to 20 skills."
            })

        seen = set()

        for name in skills:
            normalized = name.casefold()

            if not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9 .+#/&()_-]*",
                name
            ):
                raise serializers.ValidationError({
                    "skills": "Skill names must contain English characters only."
                })

            if normalized in seen:
                raise serializers.ValidationError({
                    "skills": "Duplicate skills are not allowed."
                })

            seen.add(normalized)

        # Validate mentoring skills
        mentoring_enabled = attrs.get(
            'open_to_mentoring',
            self.instance.open_to_mentoring if self.instance else False
        )

        if self.instance:
            if 'mentoring_skills' in attrs:
                raise serializers.ValidationError({
                    "mentoring_skills": (
                        "Use add_mentoring_skills and "
                        "remove_mentoring_skills to edit mentoring skills."
                    )
                })

            current_skills = list(
                self.instance.mentoring_skills.values_list(
                    'name',
                    flat=True
                )
            )

            add_skills = attrs.get('add_mentoring_skills', [])
            remove_skills = attrs.get('remove_mentoring_skills', [])

            add_normalized = [s.casefold() for s in add_skills]
            remove_normalized = [s.casefold() for s in remove_skills]

            if len(add_normalized) != len(set(add_normalized)):
                raise serializers.ValidationError({
                    "add_mentoring_skills": "Duplicate skills are not allowed."
                })

            if len(remove_normalized) != len(set(remove_normalized)):
                raise serializers.ValidationError({
                    "remove_mentoring_skills": "Duplicate skills are not allowed."
                })

            if set(add_normalized) & set(remove_normalized):
                raise serializers.ValidationError({
                    "mentoring_skills": (
                        "A skill cannot be added and removed in the same request."
                    )
                })

            final_skills = {
                skill.casefold(): skill
                for skill in current_skills
            }

            for skill in remove_skills:
                final_skills.pop(skill.casefold(), None)

            for skill in add_skills:
                final_skills.setdefault(skill.casefold(), skill)

        else:
            if attrs.get('add_mentoring_skills') or attrs.get('remove_mentoring_skills'):
                raise serializers.ValidationError({
                    "mentoring_skills": (
                        "Use mentoring_skills when creating a profile."
                    )
                })

            initial_skills = attrs.get('mentoring_skills', [])
            normalized = [s.casefold() for s in initial_skills]

            if len(normalized) != len(set(normalized)):
                raise serializers.ValidationError({
                    "mentoring_skills": "Duplicate skills are not allowed."
                })

            final_skills = {
                skill.casefold(): skill
                for skill in initial_skills
            }

        if mentoring_enabled and not final_skills:
            raise serializers.ValidationError({
                "mentoring_skills": "At least one mentoring skill is required."
            })

        if len(final_skills) > 20:
            raise serializers.ValidationError({
                "mentoring_skills": "You can have up to 20 mentoring skills."
            })

        # Validate name
        name = attrs.get(
            'name',
            self.instance.name if self.instance else None
        )

        if not name or not name.strip():
            raise serializers.ValidationError({
                "name": "Name is required."
            })

        # Validate job title
        job_title = attrs.get(
            'job_title',
            self.instance.job_title if self.instance else None
        )

        if not job_title or not job_title.strip():
            raise serializers.ValidationError({
                "job_title": "Job title is required."
            })

        if len(job_title.strip()) < 2:
            raise serializers.ValidationError({
                "job_title": "Job title must contain at least 2 characters."
            })

        return attrs

    def get_or_create_profile_skills(self, skill_names):
        result = []

        for name in skill_names:
            name = name.strip()

            skill = ProfileSkill.objects.filter(
                name__iexact=name
            ).first()

            if skill is None:
                try:
                    with transaction.atomic():
                        skill = ProfileSkill.objects.create(
                            name=name
                        )
                except IntegrityError:
                    skill = ProfileSkill.objects.get(
                        name__iexact=name
                    )

            result.append(skill)

        return result

    def get_or_create_mentoring_skills(self, skill_names):
        result = []

        for name in skill_names:
            name = name.strip()

            skill = MentoringSkill.objects.filter(
                name__iexact=name
            ).first()

            if skill is None:
                try:
                    with transaction.atomic():
                        skill = MentoringSkill.objects.create(
                            name=name
                        )
                except IntegrityError:
                    skill = MentoringSkill.objects.get(
                        name__iexact=name
                    )

            result.append(skill)

        return result


    def create(self, validated_data):
        user_data = validated_data.pop('user', {})
        username = user_data.get('username')

        skill_names = validated_data.pop('skills', [])
        mentoring_skill_names = validated_data.pop(
            'mentoring_skills', []
        )

        validated_data.pop('add_mentoring_skills', None)
        validated_data.pop('remove_mentoring_skills', None)

        with transaction.atomic():
            user = self.context['request'].user

            if username is not None:
                user.username = username
                user.save(update_fields=['username'])

            profile = super().create({
                **validated_data,
                'user': user,
            })

            skills = self.get_or_create_profile_skills(skill_names)
            profile.skills.set(skills)

            mentoring_skills = self.get_or_create_mentoring_skills(
                mentoring_skill_names
            )
            profile.mentoring_skills.set(mentoring_skills)

        return profile

    def update(self, instance, validated_data):
        skill_names = validated_data.pop('skills', None)

        add_mentoring_skills = validated_data.pop(
            'add_mentoring_skills', []
        )

        remove_mentoring_skills = validated_data.pop(
            'remove_mentoring_skills', []
        )

        # Do not replace the entire mentoring skills list during update
        validated_data.pop('mentoring_skills', None)

        user_data = validated_data.pop('user', {})
        username = user_data.get('username')

        with transaction.atomic():
            if username is not None:
                instance.user.username = username
                instance.user.save(update_fields=['username'])

            profile = super().update(instance, validated_data)

            # Update profile skills if provided
            if skill_names is not None:
                skills = self.get_or_create_profile_skills(skill_names)
                profile.skills.set(skills)

            # Remove selected mentoring skills
            for skill_name in remove_mentoring_skills:
                skill = MentoringSkill.objects.filter(
                    name__iexact=skill_name
                ).first()

                if skill:
                    profile.mentoring_skills.remove(skill)

            # Add selected mentoring skills
            if add_mentoring_skills:
                mentoring_skills = self.get_or_create_mentoring_skills(
                    add_mentoring_skills
                )
                profile.mentoring_skills.add(*mentoring_skills)

        return profile


    class Meta:
        model = Profile
        fields = [
            'public_id',
            'username',
            'name',
            'bio',
            'job_title',
            'skills',
            'skills_description',
            'avatar',
            'contact_links',
            'open_to_collaboration',
            'collaboration_description',
            'open_to_mentoring',
            'mentoring_skills',
            'add_mentoring_skills',
            'remove_mentoring_skills',
            'additional_information',
        ]

class PublicPartnerSerializer(serializers.ModelSerializer):
    username = serializers.CharField(
        source='user.username',
        read_only=True,
    )

    skills = SkillNamesField(read_only=True)
    mentoring_skills = SkillNamesField(
        child=serializers.CharField(),
        read_only=True
    )

    class Meta:
        model = Profile
        fields = [
            'public_id',
            'username',
            'name',
            'bio',
            'job_title',
            'skills',
            'skills_description',
            'avatar',
            'contact_links',
            'open_to_collaboration',
            'collaboration_description',
            'open_to_mentoring',
            'mentoring_skills',
            'additional_information',
        ]

class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        return value.strip().lower()


class PasswordResetValidateSerializer(serializers.Serializer):
    uid = serializers.CharField(required=True, allow_blank=False)
    token = serializers.CharField(required=True, allow_blank=False)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(required=True, allow_blank=False)
    token = serializers.CharField(required=True, allow_blank=False)
    new_password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
        min_length=8,
    )
    confirm_password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
        min_length=8,
    )

    def validate(self, attrs):
        if attrs.get('new_password') != attrs.get('confirm_password'):
            raise serializers.ValidationError({
                "confirm_password": ["Passwords do not match."]
            })
        return attrs


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )
    new_password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
        min_length=8,
    )
    confirm_password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
        min_length=8,
    )

    def validate(self, attrs):
        if attrs.get('new_password') != attrs.get('confirm_password'):
            raise serializers.ValidationError({
                "confirm_password": ["Passwords do not match."]
            })
        return attrs
