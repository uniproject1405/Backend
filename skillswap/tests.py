from django.contrib.auth import get_user_model
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from users.models import MentoringSkill, Profile, ProfileSkill
from .models import SkillSwapEntry


User = get_user_model()


class SkillSwapAPITests(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username='user1',
            email='user1@example.com',
            password='TestPassword123!'
        )

        self.other_user = User.objects.create_user(
            username='user2',
            email='user2@example.com',
            password='TestPassword123!'
        )

        self.client.force_authenticate(user=self.user)

        self.entries_url = reverse('my-skillswap-entries')

        self.people_url = reverse('skillswap-people')

    def create_entry(self, user=None, **kwargs):
        return SkillSwapEntry.objects.create(
            user=user or self.user,
            skill_name=kwargs.get('skill_name', 'Python'),
            title=kwargs.get('title', 'Need Python help'),
            description=kwargs.get('description', 'I need help learning Python.'),
        )

    def create_profile(
        self,
        user,
        open_to_mentoring=False,
        mentoring_skills=None
    ):
        profile = Profile.objects.create(
            user=user,
            name=f'{user.username} Name',
            job_title='Developer',
            open_to_mentoring=open_to_mentoring,
        )

        if mentoring_skills:
            for skill_name in mentoring_skills:
                skill, _ = MentoringSkill.objects.get_or_create(
                    name=skill_name
                )
                profile.mentoring_skills.add(skill)

        return profile

    def complete_profile(self):
        profile = self.create_profile(self.user)
        skill, _ = ProfileSkill.objects.get_or_create(name='Python')
        profile.skills.add(skill)
        return profile

    # -------------------------
    # Authentication
    # -------------------------

    def test_guest_can_browse_people_without_private_fields(self):
        profile = self.create_profile(self.other_user, True, ['Python'])
        profile.additional_information = 'private note'
        profile.save()
        self.client.force_authenticate(user=None)
        response = self.client.get(self.people_url, {'search': 'Python'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        person = response.data['results'][0]
        self.assertEqual(person['username'], self.other_user.username)
        self.assertNotIn('email', person)
        self.assertIsNone(person['additional_information'])
        detail = self.client.get(reverse('skillswap-person-detail', args=[profile.public_id]))
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertIsNone(detail.data['additional_information'])

    def test_entries_require_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.get(self.entries_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED
        )

    # -------------------------
    # My SkillSwap Entries
    # -------------------------

    def test_user_can_create_learning_need(self):
        self.complete_profile()
        response = self.client.post(
            self.entries_url,
            {
                'skill_name': 'Python',
                'title': 'Need Python help',
                'description': 'I want to learn Python.',
            },
            format='json'
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertTrue(
            SkillSwapEntry.objects.filter(
                user=self.user,
                skill_name='Python'
            ).exists()
        )

        self.assertNotIn('entry_type', response.data)

    def test_create_learning_need_requires_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(
            self.entries_url, {'skill_name': 'Python', 'title': 'Need help'},
            format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(SkillSwapEntry.objects.exists())

    def test_create_learning_need_rejects_missing_profile(self):
        response = self.client.post(
            self.entries_url, {'skill_name': 'Python', 'title': 'Need help'},
            format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(SkillSwapEntry.objects.filter(user=self.user).exists())

    def test_create_learning_need_rejects_incomplete_profile(self):
        self.create_profile(self.user)  # No profile skills.
        response = self.client.post(
            self.entries_url, {'skill_name': 'Python', 'title': 'Need help'},
            format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(SkillSwapEntry.objects.filter(user=self.user).exists())

    def test_create_learning_need_after_completing_profile(self):
        profile = self.create_profile(self.user)
        payload = {'skill_name': 'Python', 'title': 'Need help'}
        self.assertEqual(
            self.client.post(self.entries_url, payload, format='json').status_code,
            status.HTTP_403_FORBIDDEN
        )
        profile.skills.add(ProfileSkill.objects.create(name='Python'))
        self.assertEqual(
            self.client.post(self.entries_url, payload, format='json').status_code,
            status.HTTP_201_CREATED
        )
        self.assertEqual(SkillSwapEntry.objects.filter(user=self.user).count(), 1)

    def test_mentoring_enabled_requires_mentoring_skill(self):
        profile = self.complete_profile()
        profile.open_to_mentoring = True
        profile.save()
        payload = {'skill_name': 'Python', 'title': 'Need help'}
        self.assertEqual(
            self.client.post(self.entries_url, payload, format='json').status_code,
            status.HTTP_403_FORBIDDEN
        )
        profile.mentoring_skills.add(MentoringSkill.objects.create(name='Python'))
        self.assertEqual(
            self.client.post(self.entries_url, payload, format='json').status_code,
            status.HTTP_201_CREATED
        )

    def test_user_only_sees_own_entries(self):
        own_entry = self.create_entry(user=self.user)

        self.create_entry(
            user=self.other_user,
            title='Other user entry'
        )

        response = self.client.get(self.entries_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        returned_ids = [
            item['public_id']
            for item in response.data
        ]

        self.assertEqual(
            returned_ids,
            [str(own_entry.public_id)]
        )

    def test_incomplete_profile_can_manage_existing_learning_need(self):
        entry = self.create_entry(user=self.user)
        url = reverse('my-skillswap-entry-detail', kwargs={'public_id': entry.public_id})
        response = self.client.patch(url, {'is_active': False}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['is_active'])
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_user_cannot_access_another_users_entry(self):
        other_entry = self.create_entry(
            user=self.other_user,
            title='Private entry'
        )

        url = reverse(
            'my-skillswap-entry-detail',
            kwargs={'public_id': other_entry.public_id}
        )

        response = self.client.get(url)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND
        )

    def test_user_cannot_update_another_users_entry(self):
        other_entry = self.create_entry(
            user=self.other_user,
            title='Private entry'
        )

        url = reverse(
            'my-skillswap-entry-detail',
            kwargs={'public_id': other_entry.public_id}
        )

        response = self.client.patch(
            url,
            {'title': 'Changed title'},
            format='json'
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND
        )

    def test_duplicate_learning_need_is_rejected(self):
        self.complete_profile()
        self.create_entry(
            skill_name='Python',
            title='Need Python help'
        )

        response = self.client.post(
            self.entries_url,
            {
                'skill_name': 'python',
                'title': 'need python help',
                'description': 'Duplicate entry.',
            },
            format='json'
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

        # -------------------------
    # Pagination
    # -------------------------

    def test_people_list_pagination(self):
        for i in range(25):
            user = User.objects.create_user(
                username=f'seeker{i}',
                password='TestPassword123!'
            )

            self.create_entry(
                user=user,
                skill_name='Python',
                title=f'Need Python help {i}'
            )

        response = self.client.get(self.people_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 25)
        self.assertEqual(len(response.data['results']), 20)
        self.assertIsNotNone(response.data['next'])
        self.assertIsNone(response.data['previous'])

        next_response = self.client.get(response.data['next'])

        self.assertEqual(next_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(next_response.data['results']), 5)
        self.assertIsNone(next_response.data['next'])
        self.assertIsNotNone(next_response.data['previous'])    

    # -------------------------
    # Mentors
    # -------------------------

    def test_people_list_only_shows_active_mentors(self):
        mentor = self.create_profile(
            self.other_user,
            open_to_mentoring=True,
            mentoring_skills=['Python']
        )

        non_mentor_user = User.objects.create_user(
            username='user3',
            password='TestPassword123!'
        )

        self.create_profile(
            non_mentor_user,
            open_to_mentoring=False
        )

        inactive_user = User.objects.create_user(
            username='user4',
            password='TestPassword123!',
            is_active=False
        )

        self.create_profile(
            inactive_user,
            open_to_mentoring=True,
            mentoring_skills=['Django']
        )

        response = self.client.get(self.people_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_ids = [
            item['public_id']
            for item in response.data['results']
        ]

        self.assertEqual(
            returned_ids,
            [str(mentor.public_id)]
        )

    def test_mentor_skills_come_from_profile(self):
        mentor = self.create_profile(
            self.other_user,
            open_to_mentoring=True,
            mentoring_skills=['Python', 'Django']
        )

        response = self.client.get(self.people_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        mentor_data = next(
            item
            for item in response.data['results']
            if item['public_id'] == str(mentor.public_id)
        )

        self.assertCountEqual(
            mentor_data['mentoring_skills'],
            ['Python', 'Django']
        )

    def test_people_can_be_filtered_by_skill(self):
        python_mentor = self.create_profile(
            self.other_user,
            open_to_mentoring=True,
            mentoring_skills=['Python']
        )

        django_user = User.objects.create_user(
            username='user5',
            password='TestPassword123!'
        )

        self.create_profile(
            django_user,
            open_to_mentoring=True,
            mentoring_skills=['Django']
        )

        response = self.client.get(
            self.people_url,
            {'skill': 'Python'}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_ids = [
            item['public_id']
            for item in response.data['results']
        ]

        self.assertEqual(
            returned_ids,
            [str(python_mentor.public_id)]
        )

    def test_people_can_be_searched(self):
        mentor = self.create_profile(
            self.other_user,
            open_to_mentoring=True,
            mentoring_skills=['Python']
        )

        response = self.client.get(
            self.people_url,
            {'search': 'Python'}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_ids = [
            item['public_id']
            for item in response.data['results']
        ]

        self.assertIn(str(mentor.public_id), returned_ids)

    
    # -------------------------
    # Combined People Search
    # -------------------------

    def test_seeker_without_profile_appears_in_people_list(self):
        self.create_entry(
            user=self.other_user,
            skill_name='Python',
            title='I want to learn Python'
        )

        response = self.client.get(self.people_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        for person in response.data['results']:
            self.assertNotIn('contact_links', person)

        seeker_data = next(
            (
                item for item in response.data['results']
                if item['username'] == self.other_user.username
            ),
            None
        )

        self.assertIsNotNone(seeker_data)
        self.assertIsNone(seeker_data['public_id'])
        self.assertEqual(seeker_data['types'], ['seeker'])
        self.assertEqual(
            seeker_data['learning_needs'][0]['skill_name'],
            'Python'
        )

    def test_user_with_both_roles_appears_only_once(self):
        profile = self.create_profile(
            self.other_user,
            open_to_mentoring=True,
            mentoring_skills=['Python']
        )

        self.create_entry(
            user=self.other_user,
            skill_name='Django',
            title='I need Django help'
        )

        response = self.client.get(self.people_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        matching_users = [
            item for item in response.data['results']
            if item['username'] == self.other_user.username
        ]

        self.assertEqual(len(matching_users), 1)

        person = matching_users[0]

        self.assertEqual(person['public_id'], str(profile.public_id))
        self.assertCountEqual(
            person['types'],
            ['mentor', 'seeker']
        )
        self.assertEqual(person['mentoring_skills'], ['Python'])
        self.assertEqual(
            person['learning_needs'][0]['skill_name'],
            'Django'
        )

    def test_people_can_be_filtered_by_mentor_type(self):
        mentor = self.create_profile(
            self.other_user,
            open_to_mentoring=True,
            mentoring_skills=['Python']
        )

        seeker = User.objects.create_user(
            username='seeker1',
            password='TestPassword123!'
        )

        self.create_entry(
            user=seeker,
            skill_name='Django',
            title='Need Django help'
        )

        response = self.client.get(
            self.people_url,
            {'type': 'mentor'}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_usernames = [
            item['username']
            for item in response.data['results']
        ]

        self.assertIn(self.other_user.username, returned_usernames)
        self.assertNotIn(seeker.username, returned_usernames)

    def test_people_can_be_filtered_by_seeker_type(self):
        mentor = self.create_profile(
            self.other_user,
            open_to_mentoring=True,
            mentoring_skills=['Python']
        )

        seeker = User.objects.create_user(
            username='seeker2',
            password='TestPassword123!'
        )

        self.create_entry(
            user=seeker,
            skill_name='Django',
            title='Need Django help'
        )

        response = self.client.get(
            self.people_url,
            {'type': 'seeker'}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_usernames = [
            item['username']
            for item in response.data['results']
        ]

        self.assertIn(seeker.username, returned_usernames)
        self.assertNotIn(self.other_user.username, returned_usernames)

    def test_people_search_in_learning_need_title(self):
        self.create_entry(
            user=self.other_user,
            skill_name='Python',
            title='Advanced neural networks'
        )

        response = self.client.get(
            self.people_url,
            {'search': 'neural networks'}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_usernames = [
            item['username']
            for item in response.data['results']
        ]

        self.assertIn(self.other_user.username, returned_usernames)

    def test_people_can_be_filtered_by_seeker_skill(self):
        self.create_entry(
            user=self.other_user,
            skill_name='Machine Learning',
            title='Need help with ML'
        )

        response = self.client.get(
            self.people_url,
            {'skill': 'Machine Learning'}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_usernames = [
            item['username']
            for item in response.data['results']
        ]

        self.assertIn(self.other_user.username, returned_usernames)

    def test_invalid_people_type_returns_bad_request(self):
        response = self.client.get(
            self.people_url,
            {'type': 'invalid'}
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    
    def test_mentor_detail_returns_expected_data(self):
        profile = self.create_profile(
            self.other_user,
            open_to_mentoring=True,
            mentoring_skills=['Python', 'Django']
        )

        url = reverse(
            'skillswap-person-detail',
            kwargs={'public_id': profile.public_id}
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn('contact_links', response.data)
        self.assertEqual(response.data['username'], self.other_user.username)
        self.assertEqual(response.data['types'], ['mentor'])
        self.assertEqual(
            response.data['mentoring_skills'],
            ['Python', 'Django']
        )
        self.assertEqual(response.data['learning_needs'], [])

    def test_mentor_detail_includes_seeker_role_and_learning_needs(self):
        profile = self.create_profile(
            self.other_user,
            open_to_mentoring=True,
            mentoring_skills=['Python']
        )

        entry = self.create_entry(
            user=self.other_user,
            skill_name='Django',
            title='Need help with Django'
        )

        url = reverse(
            'skillswap-person-detail',
            kwargs={'public_id': profile.public_id}
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data['types'],
            ['mentor', 'seeker']
        )
        self.assertEqual(len(response.data['learning_needs']), 1)
        self.assertEqual(
            response.data['learning_needs'][0]['public_id'],
            str(entry.public_id)
        )
        self.assertEqual(
            response.data['learning_needs'][0]['skill_name'],
            'Django'
        )


    def test_non_mentor_detail_is_not_available(self):
        profile = self.create_profile(
            self.other_user,
            open_to_mentoring=False
        )

        url = reverse(
            'skillswap-person-detail',
            kwargs={'public_id': profile.public_id}
        )

        response = self.client.get(url)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND
        )

    def test_filter_people_by_multiple_comma_separated_skills(self):
        third_user = User.objects.create_user(
            username='user3',
            email='user3@example.com',
            password='TestPassword123!'
        )
        django_mentor = self.create_profile(
            self.user,
            open_to_mentoring=True,
            mentoring_skills=['Django']
        )
        figma_seeker = self.create_profile(self.other_user)
        self.create_entry(user=self.other_user, skill_name='Figma')
        unrelated_mentor = self.create_profile(
            third_user,
            open_to_mentoring=True,
            mentoring_skills=['Go']
        )

        response = self.client.get(self.people_url, {'skill': 'Django,Figma'})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        returned_usernames = {item['username'] for item in response.data['results']}
        self.assertIn(self.user.username, returned_usernames)
        self.assertIn(self.other_user.username, returned_usernames)
        self.assertNotIn(third_user.username, returned_usernames)
