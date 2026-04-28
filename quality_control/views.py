from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.db.models import Q

from .models import (
    QCPool,
    QCImage,
    QCAssignment,
    QCStatistics,
)
from .serializers import (
    QCPoolSerializer,
    QCImageSerializer,
    QCImageCreateSerializer,
    QCAssignmentSerializer,
    QCStatisticsSerializer,
    QCEvaluateSerializer,
    QCInsertionSerializer,
    QCReportSummarySerializer,
    QCUserRankingSerializer,
)
from .services import (
    QCInsertionService,
    QCEvaluationService,
    QCReportService,
)
from projects.models import Project
from projects.permissions import IsProjectCreatorOrAdmin, CanViewProject


class IsQCPoolOwnerOrAdmin(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.user.is_admin:
            return True
        return obj.owner == request.user


class QCPoolViewSet(viewsets.ModelViewSet):
    serializer_class = QCPoolSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        return QCPool.objects.filter(
            Q(owner=user) | Q(is_public=True) | Q(owner__is_admin=True)
        ).distinct().select_related('owner').order_by('-created_at')

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [permissions.IsAuthenticated()]
        return [IsQCPoolOwnerOrAdmin()]

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class QCImageViewSet(viewsets.ModelViewSet):
    serializer_class = QCImageSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = QCImage.objects.select_related(
            'qc_pool', 'image'
        ).prefetch_related('qc_pool__owner')
        
        pool_id = self.kwargs.get('pool_pk')
        if pool_id:
            queryset = queryset.filter(qc_pool_id=pool_id)
        
        difficulty = self.request.query_params.get('difficulty')
        if difficulty:
            queryset = queryset.filter(difficulty=difficulty)
        
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')
        
        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search) |
                Q(description__icontains=search)
            )
        
        return queryset.order_by('-created_at')

    def get_serializer_class(self):
        if self.action == 'create':
            return QCImageCreateSerializer
        return QCImageSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [permissions.IsAuthenticated()]
        return [IsQCPoolOwnerOrAdmin()]

    def perform_create(self, serializer):
        pool = get_object_or_404(QCPool, pk=self.kwargs.get('pool_pk'))
        serializer.save(qc_pool=pool)


class QCAssignmentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = QCAssignmentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = QCAssignment.objects.select_related(
            'qc_image', 'task', 'project', 'assignee'
        )
        
        project_id = self.kwargs.get('project_pk')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        assignee_id = self.request.query_params.get('assignee_id')
        if assignee_id:
            try:
                queryset = queryset.filter(assignee_id=int(assignee_id))
            except (ValueError, TypeError):
                pass
        
        is_evaluated = self.request.query_params.get('is_evaluated')
        if is_evaluated is not None:
            queryset = queryset.filter(is_evaluated=is_evaluated.lower() == 'true')
        
        passed = self.request.query_params.get('passed')
        if passed is not None:
            queryset = queryset.filter(passed=passed.lower() == 'true')
        
        return queryset.order_by('-assigned_at')

    def get_permissions(self):
        if self.action == 'list':
            return [CanViewProject()]
        return [permissions.IsAuthenticated()]

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def evaluate(self, request, project_pk=None, pk=None):
        assignment = self.get_object()
        
        if assignment.is_evaluated:
            return Response(
                {'error': '该质控任务已评估'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        serializer = QCEvaluateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        service = QCEvaluationService(assignment)
        result = service.evaluate(
            serializer.validated_data['user_annotations'],
            evaluator=request.user
        )
        
        return Response({
            'assignment_id': str(assignment.id),
            'passed': result['passed'],
            'match_score': result['overall_score'],
            'threshold': result['threshold'],
            'details': result,
        })

    @action(detail=False, methods=['post'])
    @transaction.atomic
    def insert(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        if not project.enable_quality_control:
            return Response(
                {'error': '该项目未启用质控功能'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        serializer = QCInsertionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        service = QCInsertionService(project)
        
        if serializer.validated_data.get('ratio'):
            service.ratio = serializer.validated_data['ratio']
        
        count = serializer.validated_data.get('count')
        
        if count:
            qc_images = service.select_qc_images(count)
        else:
            from tasks.models import Task
            total_tasks = Task.objects.filter(
                project=project,
                type__in=['annotation', 'review']
            ).count()
            qc_count = service.calculate_qc_count(total_tasks)
            qc_images = service.select_qc_images(qc_count)
        
        inserted = []
        for qc_img in qc_images:
            from tasks.models import Task, TaskType, TaskPriority
            
            task = Task.objects.create(
                project=project,
                image=qc_img.image,
                type=TaskType.QUALITY_CONTROL,
                priority=TaskPriority.MEDIUM,
                title=f'质控任务: {qc_img.name}',
                description='这是一个质控考核任务，请认真完成',
                instructions=qc_img.description or '请按照要求完成标注',
                min_annotations=1,
            )
            
            QCAssignment.objects.create(
                qc_image=qc_img,
                task=task,
                project=project,
            )
            
            qc_img.usage_count += 1
            qc_img.save()
            
            inserted.append({
                'task_id': str(task.id),
                'qc_image_id': str(qc_img.id),
                'qc_image_name': qc_img.name,
                'difficulty': qc_img.difficulty,
            })
        
        return Response({
            'inserted_count': len(inserted),
            'inserted_tasks': inserted,
        })


class QCStatisticsViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = QCStatisticsSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = QCStatistics.objects.select_related('user', 'project')
        
        project_id = self.kwargs.get('project_pk')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        user_id = self.request.query_params.get('user_id')
        if user_id:
            try:
                queryset = queryset.filter(user_id=int(user_id))
            except (ValueError, TypeError):
                pass
        
        min_score = self.request.query_params.get('min_score')
        if min_score:
            try:
                queryset = queryset.filter(average_score__gte=float(min_score))
            except (ValueError, TypeError):
                pass
        
        return queryset.order_by('-average_score', '-total_qc_tasks')

    @action(detail=False, methods=['get'])
    def my_stats(self, request, project_pk=None):
        if project_pk:
            project = get_object_or_404(Project, pk=project_pk)
            stats, created = QCStatistics.objects.get_or_create(
                user=request.user,
                project=project,
            )
        else:
            stats, created = QCStatistics.objects.get_or_create(
                user=request.user,
                project=None,
            )
        
        serializer = self.get_serializer(stats)
        return Response(serializer.data)


class QCReportViewSet(viewsets.ViewSet):
    permission_classes = [IsProjectCreatorOrAdmin]

    @action(detail=False, methods=['get'])
    def summary(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        service = QCReportService(project)
        summary = service.get_project_qc_summary()
        
        return Response(summary)

    @action(detail=False, methods=['get'])
    def rankings(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        service = QCReportService(project)
        rankings = service.get_user_qc_rankings()
        
        return Response(rankings)

    @action(detail=False, methods=['get'])
    def low_performers(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        service = QCReportService(project)
        
        threshold = request.query_params.get('threshold', '0.7')
        try:
            threshold = float(threshold)
        except (ValueError, TypeError):
            threshold = 0.7
        
        low_performers = service.get_low_performing_users(threshold)
        
        return Response({
            'threshold': threshold,
            'count': len(low_performers),
            'users': low_performers,
        })
