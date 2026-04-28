from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import AnnotationViewSet, MeasurementViewSet


router = DefaultRouter()
router.register(r'', AnnotationViewSet, basename='annotation')

measurement_router = DefaultRouter()
measurement_router.register(r'', MeasurementViewSet, basename='measurement')

urlpatterns = [
    path('', include(router.urls)),
]
