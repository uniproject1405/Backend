from django.contrib.auth import get_user_model
from django.db.models import Q, Prefetch

from rest_framework.response import Response
from rest_framework import generics
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.pagination import PageNumberPagination

from users.models import Profile
from users.permissions import IsProfileComplete
from .models import SkillSwapEntry
from .serializers import (
    SkillSwapEntrySerializer,
    SkillSwapPersonSerializer,
)

User = get_user_model()

class MySkillSwapEntryListCreateView(generics.ListCreateAPIView):
    serializer_class = SkillSwapEntrySerializer
    # The shared permission allows GET but checks profile completion for POST.
    permission_classes = [IsAuthenticated, IsProfileComplete]

    def get_queryset(self):
        return SkillSwapEntry.objects.filter(
            user=self.request.user
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class MySkillSwapEntryDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SkillSwapEntrySerializer
    permission_classes = [IsAuthenticated]
    lookup_field = 'public_id'

    def get_queryset(self):
        return SkillSwapEntry.objects.filter(
            user=self.request.user
        )


class SkillSwapPeoplePagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100



class SkillSwapPeopleListView(generics.GenericAPIView):
    serializer_class = SkillSwapPersonSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    pagination_class = SkillSwapPeoplePagination

    def get(self, request, *args, **kwargs):
        search = request.query_params.get(
            'search', ''
        ).strip()

        skill = request.query_params.get(
            'skill', ''
        ).strip()

        person_type = request.query_params.get(
            'type', 'all'
        ).strip().lower()

        if person_type not in ['all', 'mentor', 'seeker']:
            return Response(
                {
                    'type': [
                        'Choose one of: all, mentor, seeker.'
                    ]
                },
                status=400
            )

        users = User.objects.filter(
            is_active=True
        ).select_related(
            'profile'
        ).prefetch_related(
            'profile__mentoring_skills',
            Prefetch(
                'skillswap_entries',
                queryset=SkillSwapEntry.objects.filter(
                    is_active=True
                )
            )
        )

        if search:
            users = users.filter(
                Q(username__icontains=search) |
                Q(profile__name__icontains=search) |
                Q(profile__job_title__icontains=search) |
                Q(profile__bio__icontains=search) |
                Q(profile__mentoring_skills__name__icontains=search) |
                Q(skillswap_entries__is_active=True) & (
                    Q(skillswap_entries__skill_name__icontains=search) |
                    Q(skillswap_entries__title__icontains=search) |
                    Q(skillswap_entries__description__icontains=search)
                )
            )

        if skill:
            skill_names = [s.strip() for s in skill.split(',') if s.strip()]
            skill_q = Q()
            for skill_name in skill_names:
                skill_q |= Q(
                    profile__open_to_mentoring=True,
                    profile__mentoring_skills__name__iexact=skill_name
                ) | Q(
                    skillswap_entries__is_active=True,
                    skillswap_entries__skill_name__iexact=skill_name
                )
            users = users.filter(skill_q)

        users = users.distinct()

        people = []

        for user in users:
            profile = getattr(user, 'profile', None)

            mentoring_skills = []
            learning_needs = []
            types = []

            profile_mentoring_skills = (
                list(profile.mentoring_skills.all())
                if profile else []
            )

            is_mentor = (
                profile is not None
                and profile.open_to_mentoring
                and bool(profile_mentoring_skills)
            )

            entries = list(user.skillswap_entries.all())
            is_seeker = bool(entries)

            if is_mentor:
                types.append('mentor')
                mentoring_skills = [
                    skill.name for skill in profile_mentoring_skills
                ]

            if is_seeker:
                types.append('seeker')
                learning_needs = [
                    {
                        'public_id': str(entry.public_id),
                        'skill_name': entry.skill_name,
                        'title': entry.title,
                        'description': entry.description,
                    }
                    for entry in entries
                ]

            if person_type == 'mentor' and not is_mentor:
                continue

            if person_type == 'seeker' and not is_seeker:
                continue

            if not is_mentor and not is_seeker:
                continue

            people.append({
                'public_id': str(profile.public_id) if profile else None,
                'username': user.username,
                'name': profile.name if profile else None,
                'bio': profile.bio if profile else None,
                'job_title': profile.job_title if profile else None,
                'types': types,
                'mentoring_skills': mentoring_skills,
                'learning_needs': learning_needs,
                'avatar': (
                    request.build_absolute_uri(profile.avatar.url)
                    if profile and profile.avatar
                    else None
                ),
                'open_to_mentoring': (
                    profile.open_to_mentoring
                    if profile else False
                ),
                'additional_information': (
                    profile.additional_information
                    if profile and profile.open_to_mentoring and profile.additional_information
                    else None
                ),

            })

        page = self.paginate_queryset(people)

        serializer = self.get_serializer(
            page if page is not None else people,
            many=True
        )

        if page is not None:
            return self.get_paginated_response(
                serializer.data
            )

        return Response(serializer.data)



class SkillSwapPersonDetailView(generics.RetrieveAPIView):
    serializer_class = SkillSwapPersonSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    lookup_field = 'public_id'

    def get_queryset(self):
        return Profile.objects.filter(
            open_to_mentoring=True,
            user__is_active=True,
            mentoring_skills__isnull=False,
        ).select_related(
            'user'
        ).prefetch_related(
            'mentoring_skills',
        ).distinct()

    def retrieve(self, request, *args, **kwargs):
        profile = self.get_object()

        entries = list(
            SkillSwapEntry.objects.filter(
                user=profile.user,
                is_active=True
            )
        )

        data = {
            'public_id': str(profile.public_id),
            'username': profile.user.username,
            'name': profile.name,
            'bio': profile.bio,
            'job_title': profile.job_title,
            'types': (
                ['mentor', 'seeker']
                if entries else ['mentor']
            ),
            'mentoring_skills': [
                skill.name
                for skill in profile.mentoring_skills.all()
            ],
            'learning_needs': [
                {
                    'public_id': str(entry.public_id),
                    'skill_name': entry.skill_name,
                    'title': entry.title,
                    'description': entry.description,
                }
                for entry in entries
            ],
            'avatar': (
                request.build_absolute_uri(profile.avatar.url)
                if profile.avatar
                else None
            ),
            'open_to_mentoring': profile.open_to_mentoring,
            'additional_information': (
                profile.additional_information
                if profile.open_to_mentoring
                else None
            ),
        }

        serializer = self.get_serializer(data)
        return Response(serializer.data)
