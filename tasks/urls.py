from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import TaskViewSet, TaskCommentViewSet


router = DefaultRouter()
router.register(r'', TaskViewSet, basename='task')

comment_router = DefaultRouter()
comment_router.register(r'', TaskCommentViewSet, basename='task-comment')

urlpatterns = [
    path('', include(router.urls)),
]
