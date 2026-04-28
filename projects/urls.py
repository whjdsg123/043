from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import ProjectViewSet, ProjectMemberViewSet, LabelViewSet


router = DefaultRouter()
router.register(r'', ProjectViewSet, basename='project')

member_router = DefaultRouter()
member_router.register(r'', ProjectMemberViewSet, basename='project-members')

label_router = DefaultRouter()
label_router.register(r'', LabelViewSet, basename='project-labels')

urlpatterns = [
    path('', include(router.urls)),
    path('<uuid:project_pk>/members/', include(member_router.urls)),
    path('<uuid:project_pk>/labels/', include(label_router.urls)),
]
