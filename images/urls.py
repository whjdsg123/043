from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import ImageViewSet, ImageSeriesViewSet, ImageTagViewSet


router = DefaultRouter()
router.register(r'', ImageViewSet, basename='image')

series_router = DefaultRouter()
series_router.register(r'', ImageSeriesViewSet, basename='image-series')

tag_router = DefaultRouter()
tag_router.register(r'', ImageTagViewSet, basename='image-tags')

urlpatterns = [
    path('', include(router.urls)),
    path('<uuid:image_pk>/tags/', include(tag_router.urls)),
]
