from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.utils import timezone
from django.db.models import Q

from .models import (
    Task,
    TaskStatus,
    TaskType,
    TaskPriority,
    AssignmentStrategy,
    TaskStatusHistory,
    TaskComment,
    UserWorkload,
)
from .serializers import (
    TaskSerializer,
    TaskCreateSerializer,
    TaskUpdateSerializer,
    TaskListSerializer,
    TaskReassignSerializer,
    TaskCommentSerializer,
    TaskCommentCreateSerializer,
    UserWorkloadSerializer,
    BatchAssignSerializer,
    ProgressSummarySerializer,
)
from .assignment import TaskAssignmentService, ProgressTrackingService
from projects.models import Project, ProjectMember, ProjectRole
from projects.permissions import IsProjectCreatorOrAdmin, CanViewProject
from images.models import Image


class IsTaskAssigneeOrCreatorOrAdmin(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.user.is_admin:
            return True
        if obj.project.creator == request.user:
            return True
        if obj.assignee == request.user:
            return True
        return False


class TaskViewSet(viewsets.ModelViewSet):
    serializer_class = TaskSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Task.objects.select_related(
            'project', 'image', 'assignee', 'created_by', 'parent_task'
        ).prefetch_related(
            'assignment_history', 'status_history', 'comments'
        ).order_by('-created_at')
        
        project_id = self.kwargs.get('project_pk')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        status = self.request.query_params.get('status')
        if status:
            queryset = queryset.filter(status=status)
        
        task_type = self.request.query_params.get('type')
        if task_type:
            queryset = queryset.filter(type=task_type)
        
        priority = self.request.query_params.get('priority')
        if priority:
            queryset = queryset.filter(priority=priority)
        
        assignee_id = self.request.query_params.get('assignee_id')
        if assignee_id:
            try:
                queryset = queryset.filter(assignee_id=int(assignee_id))
            except (ValueError, TypeError):
                pass
        
        is_overdue = self.request.query_params.get('is_overdue')
        if is_overdue is not None:
            now = timezone.now()
            if is_overdue.lower() == 'true':
                queryset = queryset.filter(
                    due_date__lt=now,
                    status__in=[
                        TaskStatus.PENDING,
                        TaskStatus.ASSIGNED,
                        TaskStatus.IN_PROGRESS,
                        TaskStatus.PAUSED,
                    ]
                )
            else:
                queryset = queryset.filter(
                    Q(due_date__gte=now) | Q(due_date__isnull=True)
                )
        
        if not self.request.user.is_admin:
            queryset = queryset.filter(
                Q(project__creator=self.request.user) |
                Q(assignee=self.request.user) |
                Q(project__members__user=self.request.user)
            ).distinct()
        
        return queryset

    def get_serializer_class(self):
        if self.action == 'list':
            return TaskListSerializer
        elif self.action == 'retrieve':
            return TaskSerializer
        elif self.action == 'create':
            return TaskCreateSerializer
        elif self.action in ['update', 'partial_update']:
            return TaskUpdateSerializer
        return TaskSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'progress', 'my_tasks']:
            return [CanViewProject()]
        elif self.action in ['create', 'destroy', 'batch_assign', 'auto_assign', 'reassign']:
            return [IsProjectCreatorOrAdmin()]
        elif self.action in ['start', 'pause', 'complete', 'add_comment']:
            return [IsTaskAssigneeOrCreatorOrAdmin()]
        return [permissions.IsAuthenticated()]

    @transaction.atomic
    def create(self, request, project_pk=None, *args, **kwargs):
        project = get_object_or_404(Project, pk=project_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        image = serializer.validated_data.get('image')
        if image and image.project != project:
            return Response(
                {'error': '影像不属于该项目'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        assignee = serializer.validated_data.get('assignee')
        if assignee:
            if not ProjectMember.objects.filter(project=project, user=assignee).exists():
                return Response(
                    {'error': '被分配人不是项目成员'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        
        task = Task.objects.create(
            project=project,
            created_by=request.user,
            **serializer.validated_data
        )
        
        if assignee:
            from .models import TaskAssignmentHistory, TaskStatusHistory
            
            TaskAssignmentHistory.objects.create(
                task=task,
                to_user=assignee,
                assigned_by=request.user,
                strategy=AssignmentStrategy.MANUAL,
            )
            
            TaskStatusHistory.objects.create(
                task=task,
                from_status=TaskStatus.PENDING,
                to_status=TaskStatus.ASSIGNED,
                changed_by=request.user,
                comment='任务分配',
            )
            
            task.status = TaskStatus.ASSIGNED
            task.assignment_strategy = AssignmentStrategy.MANUAL
            task.save()
        
        return Response(
            TaskSerializer(task, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=False, methods=['post'])
    @transaction.atomic
    def batch_assign(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        serializer = BatchAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        service = TaskAssignmentService(project)
        service.set_current_user(request.user)
        
        strategy = serializer.validated_data['strategy']
        task_type = serializer.validated_data.get('task_type')
        task_ids = serializer.validated_data.get('task_ids')
        
        if task_ids:
            tasks = list(Task.objects.filter(
                project=project,
                id__in=task_ids,
                status=TaskStatus.PENDING
            ))
        else:
            tasks_query = Task.objects.filter(
                project=project,
                status=TaskStatus.PENDING,
                assignee__isnull=True
            )
            if task_type:
                tasks_query = tasks_query.filter(type=task_type)
            tasks = list(tasks_query)
        
        if not tasks:
            return Response(
                {'error': '没有可分配的任务'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if strategy == AssignmentStrategy.ROUND_ROBIN:
            results, error = service.assign_round_robin(tasks, task_type or TaskType.ANNOTATION)
        elif strategy == AssignmentStrategy.SKILL_BASED:
            results, error = service.assign_skill_based(tasks, task_type or TaskType.ANNOTATION)
        else:
            results, error = service.assign_load_balance(tasks, task_type or TaskType.ANNOTATION)
        
        if error:
            return Response(
                {'error': error},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        return Response({
            'assigned_count': len(results),
            'assignments': results,
        })

    @action(detail=False, methods=['post'])
    @transaction.atomic
    def auto_assign(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        strategy = request.data.get('strategy', AssignmentStrategy.LOAD_BALANCE)
        
        service = TaskAssignmentService(project)
        service.set_current_user(request.user)
        
        results, error = service.auto_assign_pending_tasks(strategy)
        
        if error:
            return Response(
                {'message': error},
                status=status.HTTP_200_OK
            )
        
        return Response({
            'assigned_count': len(results),
            'assignments': results,
        })

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def reassign(self, request, project_pk=None, pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        task = self.get_object()
        
        serializer = TaskReassignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        from django.contrib.auth import get_user_model
        User = get_user_model()
        
        try:
            new_user = User.objects.get(id=serializer.validated_data['user_id'])
        except User.DoesNotExist:
            return Response(
                {'error': '用户不存在'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if not ProjectMember.objects.filter(project=project, user=new_user).exists():
            return Response(
                {'error': '新分配人不是项目成员'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        service = TaskAssignmentService(project)
        service.set_current_user(request.user)
        
        old_user = service.reassign_task(
            task,
            new_user,
            serializer.validated_data.get('reason', '')
        )
        
        return Response({
            'task_id': str(task.id),
            'old_assignee': old_user.id if old_user else None,
            'new_assignee': new_user.id,
            'message': '任务已重新分配',
        })

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def start(self, request, project_pk=None, pk=None):
        task = self.get_object()
        
        if task.status not in [TaskStatus.ASSIGNED, TaskStatus.PAUSED]:
            return Response(
                {'error': '任务状态不允许开始'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        TaskStatusHistory.objects.create(
            task=task,
            from_status=task.status,
            to_status=TaskStatus.IN_PROGRESS,
            changed_by=request.user,
            comment='开始任务',
        )
        
        task.status = TaskStatus.IN_PROGRESS
        if not task.started_at:
            task.started_at = timezone.now()
        task.save()
        
        return Response({
            'task_id': str(task.id),
            'status': task.status,
            'started_at': task.started_at,
        })

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def pause(self, request, project_pk=None, pk=None):
        task = self.get_object()
        
        if task.status != TaskStatus.IN_PROGRESS:
            return Response(
                {'error': '任务不在进行中'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        reason = request.data.get('reason', '')
        
        TaskStatusHistory.objects.create(
            task=task,
            from_status=task.status,
            to_status=TaskStatus.PAUSED,
            changed_by=request.user,
            comment=reason or '暂停任务',
        )
        
        task.status = TaskStatus.PAUSED
        task.save()
        
        return Response({
            'task_id': str(task.id),
            'status': task.status,
        })

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def complete(self, request, project_pk=None, pk=None):
        task = self.get_object()
        
        if task.status not in [TaskStatus.IN_PROGRESS, TaskStatus.PAUSED]:
            return Response(
                {'error': '任务状态不允许完成'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        comment = request.data.get('comment', '')
        
        TaskStatusHistory.objects.create(
            task=task,
            from_status=task.status,
            to_status=TaskStatus.COMPLETED,
            changed_by=request.user,
            comment=comment or '完成任务',
        )
        
        task.status = TaskStatus.COMPLETED
        task.completed_at = timezone.now()
        task.progress = 100.0
        task.save()
        
        return Response({
            'task_id': str(task.id),
            'status': task.status,
            'completed_at': task.completed_at,
        })

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def add_comment(self, request, project_pk=None, pk=None):
        task = self.get_object()
        
        serializer = TaskCommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        comment = TaskComment.objects.create(
            task=task,
            user=request.user,
            **serializer.validated_data
        )
        
        return Response(
            TaskCommentSerializer(comment, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=False, methods=['get'])
    def my_tasks(self, request, project_pk=None):
        queryset = self.get_queryset().filter(assignee=request.user)
        
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = TaskListSerializer(page, many=True, context={'request': request})
            return self.get_paginated_response(serializer.data)
        
        serializer = TaskListSerializer(queryset, many=True, context={'request': request})
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def progress(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        service = ProgressTrackingService(project)
        progress_data = service.get_project_progress()
        
        return Response(progress_data)

    @action(detail=False, methods=['get'])
    def user_progress(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        user = request.user
        
        service = ProgressTrackingService(project)
        progress_data = service.get_user_progress(user)
        
        return Response(progress_data)

    @action(detail=False, methods=['get'])
    def workloads(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        workloads = UserWorkload.objects.filter(
            user__project_memberships__project=project
        ).select_related('user').order_by('-accuracy_rate', '-efficiency_score')
        
        serializer = UserWorkloadSerializer(workloads, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def stats(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        tasks = Task.objects.filter(project=project)
        
        stats = {
            'total': tasks.count(),
            'by_status': {},
            'by_type': {},
            'by_priority': {},
        }
        
        for status_val in TaskStatus.choices:
            count = tasks.filter(status=status_val[0]).count()
            if count > 0:
                stats['by_status'][status_val[0]] = {
                    'label': status_val[1],
                    'count': count
                }
        
        for type_val in TaskType.choices:
            count = tasks.filter(type=type_val[0]).count()
            if count > 0:
                stats['by_type'][type_val[0]] = {
                    'label': type_val[1],
                    'count': count
                }
        
        for priority_val in TaskPriority.choices:
            count = tasks.filter(priority=priority_val[0]).count()
            if count > 0:
                stats['by_priority'][priority_val[0]] = {
                    'label': priority_val[1],
                    'count': count
                }
        
        return Response(stats)


class TaskCommentViewSet(viewsets.ModelViewSet):
    serializer_class = TaskCommentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        task_id = self.kwargs.get('task_pk')
        return TaskComment.objects.filter(task_id=task_id).order_by('-created_at')

    def perform_create(self, serializer):
        task = get_object_or_404(Task, pk=self.kwargs.get('task_pk'))
        serializer.save(task=task, user=self.request.user)
