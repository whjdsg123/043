from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CollaborationSessionViewSet


router = DefaultRouter()
router.register(r'', CollaborationSessionViewSet, basename='collaboration-session')

urlpatterns = [
    path('', include(router.urls)),
]
