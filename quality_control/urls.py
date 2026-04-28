from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_nested import routers
from .views import (
    QCPoolViewSet,
    QCImageViewSet,
    QCAssignmentViewSet,
    QCStatisticsViewSet,
    QCReportViewSet,
)


router = DefaultRouter()
router.register(r'pools', QCPoolViewSet, basename='qc-pool')
router.register(r'reports', QCReportViewSet, basename='qc-report')


qc_pools_router = routers.NestedDefaultRouter(router, r'pools', lookup='pool')
qc_pools_router.register(r'images', QCImageViewSet, basename='qc-pool-images')

urlpatterns = [
    path('', include(router.urls)),
    path('', include(qc_pools_router.urls)),
]
