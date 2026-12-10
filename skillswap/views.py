from django.db.models import Exists, OuterRef, Q, Prefetch
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination

from users.models import Profile
from .models import SkillSwapEntry
from .serializers import SkillSwapEntrySerializer, SkillSwapPersonSerializer


class MySkillSwapEntryListCreateView(generics.ListCreateAPIView):
    serializer_class = SkillSwapEntrySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return SkillSwapEntry.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class MySkillSwapEntryDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SkillSwapEntrySerializer
    permission_classes = [IsAuthenticated]
    lookup_field = 'public_id'

    def get_queryset(self):
        return SkillSwapEntry.objects.filter(user=self.request.user)


class SkillSwapPeoplePagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class SkillSwapPeopleListView(generics.ListAPIView):
    serializer_class = SkillSwapPersonSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = SkillSwapPeoplePagination

    def get_queryset(self):
        offers = SkillSwapEntry.objects.filter(
            user_id=OuterRef('user_id'),
            entry_type=SkillSwapEntry.EntryType.OFFER,
            is_active=True
        )

        search = self.request.query_params.get('search', '').strip()
        skill = self.request.query_params.get('skill', '').strip()
        available = self.request.query_params.get('available', '').lower()

        if search:
            offers = offers.filter(
                Q(skill_name__icontains=search) |
                Q(title__icontains=search) |
                Q(description__icontains=search)
            )

        if skill:
            offers = offers.filter(skill_name__iexact=skill)

        queryset = Profile.objects.annotate(
            has_matching_offer=Exists(offers)
        ).filter(
            has_matching_offer=True
        ).select_related('user').prefetch_related(
            'skills',
            Prefetch(
                'user__skillswap_entries',
                queryset=SkillSwapEntry.objects.filter(
                    entry_type=SkillSwapEntry.EntryType.OFFER,
                    is_active=True
                ).order_by('-created_at'),
                to_attr='active_skillswap_offers'
            )
        )

        if available in ['true', '1', 'yes']:
            queryset = queryset.filter(open_to_mentoring=True)

        return queryset.distinct()

class SkillSwapPersonDetailView(generics.RetrieveAPIView):
    serializer_class = SkillSwapPersonSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = 'public_id'

    def get_queryset(self):
        return Profile.objects.filter(
            user__skillswap_entries__entry_type=SkillSwapEntry.EntryType.OFFER,
            user__skillswap_entries__is_active=True
        ).select_related('user').prefetch_related(
            'skills',
            Prefetch(
                'user__skillswap_entries',
                queryset=SkillSwapEntry.objects.filter(
                    entry_type=SkillSwapEntry.EntryType.OFFER,
                    is_active=True
                ).order_by('-created_at'),
                to_attr='active_skillswap_offers'
            )
        ).distinct()