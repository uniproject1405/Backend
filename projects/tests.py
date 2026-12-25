from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Project, ProjectMember, Skill

User = get_user_model()


class PublicStatsTests(TestCase):
    def test_public_stats_return_real_database_counts(self):
        owner = User.objects.create_user(
            username="stats_owner",
            email="stats_owner@example.com",
            password="StrongPassword123!",
        )
        member = User.objects.create_user(
            username="stats_member",
            email="stats_member@example.com",
            password="StrongPassword123!",
        )
        Skill.objects.create(name="React")
        Skill.objects.create(name="Django")
        p1 = Project.objects.create(
            title="Open App",
            goal="Goal",
            creator=owner,
            capacity=3,
            status=Project.STATUS_OPEN,
            project_type=Project.PROJECT_TYPE_STARTUP,
        )
        Project.objects.create(
            title="Closed App",
            goal="Goal",
            creator=owner,
            capacity=2,
            status=Project.STATUS_CLOSED,
            project_type=Project.PROJECT_TYPE_RESEARCH,
        )
        ProjectMember.objects.create(project=p1, user=member)

        response = self.client.get("/api/projects/public-stats/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["open_projects"], 1)
        self.assertEqual(data["closed_projects"], 1)
        self.assertEqual(data["total_projects"], 2)
        self.assertEqual(data["total_users"], 2)
        self.assertEqual(data["total_skills"], 2)
        self.assertEqual(data["total_memberships"], 1)
        self.assertEqual(data["project_types"]["startup"], 1)
        self.assertEqual(data["project_types"]["research"], 1)


class ExploreProjectsFilterTests(TestCase):
    def test_explore_filters_by_comma_separated_skills(self):
        creator = User.objects.create_user(
            username="explore_owner",
            email="explore_owner@example.com",
            password="StrongPassword123!",
        )
        react = Skill.objects.create(name="React")
        django = Skill.objects.create(name="Django")
        go_skill = Skill.objects.create(name="Go")

        p_react = Project.objects.create(
            title="React Project",
            goal="Goal",
            creator=creator,
            capacity=2,
            status=Project.STATUS_OPEN,
        )
        p_react.skills.add(react)

        p_django = Project.objects.create(
            title="Django Project",
            goal="Goal",
            creator=creator,
            capacity=2,
            status=Project.STATUS_OPEN,
        )
        p_django.skills.add(django)

        p_go = Project.objects.create(
            title="Go Project",
            goal="Goal",
            creator=creator,
            capacity=2,
            status=Project.STATUS_OPEN,
        )
        p_go.skills.add(go_skill)

        response = self.client.get("/api/projects/explore/", {"skill": "React,Django"})
        self.assertEqual(response.status_code, 200)
        titles = {item["title"] for item in response.json()}
        self.assertEqual(titles, {"React Project", "Django Project"})


class ProjectCategoryTests(TestCase):
    def setUp(self):
        self.creator = User.objects.create_user(username="category_owner")
        self.react = Skill.objects.create(name="React")
        for kind in ("startup", "learning", "research", "personal", "other", ""):
            for status in ("open", "closed"):
                project = Project.objects.create(
                    title=f"{kind or 'uncategorized'} {status}",
                    goal="Goal",
                    creator=self.creator,
                    capacity=2,
                    status=status,
                    project_type=kind,
                    custom_project_type="Art" if kind == "other" else "",
                )
                if kind in ("startup", "personal"):
                    project.skills.add(self.react)

    def titles(self, **params):
        response = self.client.get("/api/projects/explore/", params)
        self.assertEqual(response.status_code, 200)
        return {item["title"] for item in response.json()}

    def test_filter_each_category(self):
        for kind in ("startup", "learning", "research", "personal"):
            self.assertEqual(self.titles(project_type=kind), {f"{kind} open"})

    def test_group_matches_public_stats_including_uncategorized(self):
        expected = {"personal open", "other open", "uncategorized open"}
        self.assertEqual(self.titles(project_type="personal,other"), expected)
        closed = self.titles(project_type="personal,other", status="closed")
        stats = self.client.get("/api/projects/public-stats/").json()["project_types"]
        self.assertEqual(len(expected) + len(closed), stats["personal"] + stats["other"])

    def test_combines_type_status_search_and_skill(self):
        self.assertEqual(
            self.titles(project_type="personal,other", status="closed",
                        search="personal", skill="React"),
            {"personal closed"},
        )

    def test_no_category_returns_all_open_projects(self):
        self.assertEqual(len(self.titles()), 6)

    def test_invalid_category_is_rejected(self):
        response = self.client.get("/api/projects/explore/", {"project_type": "startup,invalid"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("project_type", response.json())

    def test_serializer_persists_all_categories(self):
        from .serializers import ProjectSerializer

        for kind, _ in Project.PROJECT_TYPE_CHOICES:
            serializer = ProjectSerializer(data={
                "title": f"New {kind}", "goal": "Goal", "capacity": 2,
                "skills": ["React"], "project_type": kind,
                "custom_project_type": "Art" if kind == "other" else "",
            })
            self.assertTrue(serializer.is_valid(), serializer.errors)
            project = serializer.save(creator=self.creator)
            project.refresh_from_db()
            self.assertEqual(project.project_type, kind)
            self.assertEqual(project.custom_project_type, "Art" if kind == "other" else "")
            self.assertIn(project.title, self.titles(project_type=kind))

    def test_other_requires_custom_type(self):
        from .serializers import ProjectSerializer

        serializer = ProjectSerializer(data={
            "title": "New project", "goal": "Goal", "capacity": 2,
            "skills": ["React"], "project_type": "other", "custom_project_type": "",
        })
        self.assertFalse(serializer.is_valid())
        self.assertIn("custom_project_type", serializer.errors)
