from django.contrib.auth import get_user_model
from django.db import models
from django.db.models import Count
from django.shortcuts import get_object_or_404

from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.filters import SearchFilter, OrderingFilter
from rest_framework.permissions import AllowAny, IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Project, Skill, ProjectMember
from .permissions import IsCreatorOrReadOnly
from .serializers import (
    ProjectSerializer,
    MyProjectsSerializer,
    SkillSerializer,
    ProjectMemberSerializer,
)

from users.permissions import IsProfileComplete

class ProjectListCreateView(generics.ListCreateAPIView):
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer

    permission_classes = [
        IsAuthenticatedOrReadOnly,
        IsProfileComplete,
    ]

    filter_backends = [SearchFilter]
    search_fields = ['title']

    def perform_create(self, serializer):
        serializer.save(creator=self.request.user)


class ProjectDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer
    permission_classes = [IsCreatorOrReadOnly]
    lookup_field = 'public_id'

class MyProjectsView(generics.ListAPIView):
    serializer_class = MyProjectsSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        return Project.objects.filter(
            models.Q(creator=user) | models.Q(members__user=user)
        ).distinct()


class ExploreProjectsView(generics.ListAPIView):
    serializer_class = ProjectSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    filter_backends = [SearchFilter, OrderingFilter]

    search_fields = ['title', 'description', 'skills__name']

    ordering_fields = ['created_at']
    ordering = ['-created_at']

    def get_queryset(self):
        queryset = Project.objects.all()
        status = self.request.query_params.get('status', Project.STATUS_OPEN)

        valid_statuses = [Project.STATUS_OPEN, Project.STATUS_CLOSED]
        if status not in valid_statuses:
            raise serializers.ValidationError({
                'status': 'Invalid status. Choose either open or closed.'
            })

        queryset = queryset.filter(status=status)

        raw_types = self.request.query_params.get('project_type')
        if raw_types:
            project_types = [value.strip() for value in raw_types.split(',')]
            valid_types = {value for value, _ in Project.PROJECT_TYPE_CHOICES}
            if any(value not in valid_types for value in project_types):
                raise serializers.ValidationError({
                    'project_type': 'Invalid project type.'
                })

            # Public stats already include uncategorized projects in "other".
            # Keep the landing-page counts and filtered results consistent.
            if Project.PROJECT_TYPE_OTHER in project_types:
                project_types.append('')
            queryset = queryset.filter(project_type__in=project_types)

        raw_skills = self.request.query_params.get('skill')
        if raw_skills:
            skill_names = [s.strip() for s in raw_skills.split(',') if s.strip()]
            if skill_names:
                skill_query = models.Q()
                for name in skill_names:
                    skill_query |= models.Q(skills__name__iexact=name)

                queryset = queryset.filter(skill_query).distinct()

        return queryset

class ProjectMembersView(generics.ListAPIView):
    serializer_class = ProjectMemberSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        public_id = self.kwargs.get('public_id')

        return ProjectMember.objects.filter(
            project__public_id=public_id
        ).select_related('user')


class ProjectMemberDetailView(generics.DestroyAPIView):
    """
    Remove a member from the project or allow a member to leave.
    If removal frees capacity on a closed project, the project automatically re-opens.
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, public_id, member_public_id):
        project = get_object_or_404(
            Project,
            public_id=public_id
        )

        member = get_object_or_404(
            ProjectMember.objects.select_related('user__profile'),
            project=project,
            user__profile__public_id=member_public_id
        )

        is_creator = project.creator_id == request.user.id
        is_self = member.user_id == request.user.id

        if not is_creator and not is_self:
            raise PermissionDenied(
                "You are not authorized to remove this member."
            )

        member.delete()

        if (
            project.status == Project.STATUS_CLOSED
            and project.members.count() < project.capacity
        ):
            project.status = Project.STATUS_OPEN
            project.save(update_fields=['status', 'updated_at'])

        # HTTP 204 must carry an empty body so reverse proxies do not fail framing.
        return Response(status=status.HTTP_204_NO_CONTENT)


class PublicProjectStatsView(APIView):
    """
    Real database counts for the public landing page (no mock numbers).
    """
    permission_classes = [AllowAny]

    def get(self, request):
        User = get_user_model()
        type_rows = Project.objects.values('project_type').annotate(total=Count('id'))
        type_counts = {key: 0 for key, _ in Project.PROJECT_TYPE_CHOICES}
        for row in type_rows:
            key = row['project_type'] or Project.PROJECT_TYPE_OTHER
            type_counts[key] = type_counts.get(key, 0) + row['total']

        return Response(
            {
                'open_projects': Project.objects.filter(status=Project.STATUS_OPEN).count(),
                'closed_projects': Project.objects.filter(status=Project.STATUS_CLOSED).count(),
                'total_projects': Project.objects.count(),
                'total_users': User.objects.filter(is_active=True).count(),
                'total_skills': Skill.objects.count(),
                'total_memberships': ProjectMember.objects.count(),
                'project_types': type_counts,
            },
            status=status.HTTP_200_OK,
        )
