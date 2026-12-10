from django.urls import path

from .views import (
    MySkillSwapEntryListCreateView,
    MySkillSwapEntryDetailView,
    SkillSwapPeopleListView,
    SkillSwapPersonDetailView
)

urlpatterns = [
    path('my-entries/', MySkillSwapEntryListCreateView.as_view(), name='my-skillswap-entries'),
    path('my-entries/<uuid:public_id>/', MySkillSwapEntryDetailView.as_view(), name='my-skillswap-entry-detail'),
    path('people/', SkillSwapPeopleListView.as_view(), name='skillswap-people'),
    path('people/<uuid:public_id>/', SkillSwapPersonDetailView.as_view(), name='skillswap-person-detail'),
]
