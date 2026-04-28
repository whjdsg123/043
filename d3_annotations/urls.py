from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    VolumeDataViewSet,
    Annotation3DViewSet,
    SliceAnnotationViewSet,
    MPRConfigViewSet,
    VolumeMeasurementViewSet,
)


router = DefaultRouter()
router.register(r'', VolumeDataViewSet, basename='volume')
router.register(r'(?P<volume_pk>[\w-]+)/annotations', Annotation3DViewSet, basename='volume-annotation')
router.register(r'(?P<volume_pk>[\w-]+)/slice-annotations', SliceAnnotationViewSet, basename='volume-slice-annotation')
router.register(r'(?P<volume_pk>[\w-]+)/mpr-configs', MPRConfigViewSet, basename='volume-mpr-config')
router.register(r'(?P<volume_pk>[\w-]+)/measurements', VolumeMeasurementViewSet, basename='volume-measurement')

urlpatterns = [
    path('', include(router.urls)),
]
