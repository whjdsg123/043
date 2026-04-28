from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.contrib.auth import get_user_model
from django.db import transaction

from .models import (
    Project,
    ProjectMember,
    Label,
    ProjectSetting,
    ProjectStatus,
    ProjectRole,
)
from .serializers import (
    ProjectSerializer,
    ProjectCreateSerializer,
    ProjectDetailSerializer,
    ProjectUpdateSerializer,
    ProjectListSerializer,
    ProjectMemberSerializer,
    ProjectMemberCreateSerializer,
    LabelSerializer,
    LabelCreateSerializer,
    ProjectSettingSerializer,
)
from .permissions import (
    IsProjectCreatorOrAdmin,
    CanManageProject,
    CanViewProject,
)

User = get_user_model()


class ProjectViewSet(viewsets.ModelViewSet):
    queryset = Project.objects.all().select_related('creator').prefetch_related('members')
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.action == 'list':
            return ProjectListSerializer
        elif self.action == 'retrieve':
            return ProjectDetailSerializer
        elif self.action == 'create':
            return ProjectCreateSerializer
        elif self.action in ['update', 'partial_update']:
            return ProjectUpdateSerializer
        return ProjectSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [permissions.IsAuthenticated()]
        elif self.action in ['create']:
            return [CanManageProject()]
        elif self.action in ['update', 'partial_update', 'destroy']:
            return [IsProjectCreatorOrAdmin()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        user = self.request.user
        if user.is_admin:
            return Project.objects.all().select_related('creator').prefetch_related('members')
        
        created_projects = Project.objects.filter(creator=user)
        member_projects = Project.objects.filter(members__user=user)
        
        return (created_projects | member_projects).distinct().select_related('creator').prefetch_related('members')

    def perform_destroy(self, instance):
        instance.status = ProjectStatus.ARCHIVED
        instance.save()

    @action(detail=True, methods=['post'], permission_classes=[IsProjectCreatorOrAdmin])
    def activate(self, request, pk=None):
        project = self.get_object()
        project.status = ProjectStatus.ACTIVE
        project.save()
        return Response({'message': '项目已激活', 'status': project.status})

    @action(detail=True, methods=['post'], permission_classes=[IsProjectCreatorOrAdmin])
    def pause(self, request, pk=None):
        project = self.get_object()
        project.status = ProjectStatus.PAUSED
        project.save()
        return Response({'message': '项目已暂停', 'status': project.status})

    @action(detail=True, methods=['post'], permission_classes=[IsProjectCreatorOrAdmin])
    def complete(self, request, pk=None):
        project = self.get_object()
        project.status = ProjectStatus.COMPLETED
        project.save()
        return Response({'message': '项目已完成', 'status': project.status})

    @action(detail=True, methods=['post'], permission_classes=[IsProjectCreatorOrAdmin])
    def archive(self, request, pk=None):
        project = self.get_object()
        project.status = ProjectStatus.ARCHIVED
        project.save()
        return Response({'message': '项目已归档', 'status': project.status})

    @action(detail=True, methods=['get', 'put'], permission_classes=[IsProjectCreatorOrAdmin])
    def settings(self, request, pk=None):
        project = self.get_object()
        try:
            settings = project.settings
        except ProjectSetting.DoesNotExist:
            settings = ProjectSetting.objects.create(project=project)

        if request.method == 'GET':
            serializer = ProjectSettingSerializer(settings)
            return Response(serializer.data)

        serializer = ProjectSettingSerializer(settings, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def stats(self, request, pk=None):
        project = self.get_object()
        return Response({
            'image_count': project.image_count,
            'annotation_count': project.annotation_count,
            'completed_count': project.completed_count,
            'progress': round((project.completed_count / project.image_count) * 100, 2) if project.image_count > 0 else 0,
            'member_count': project.members.count(),
            'label_count': project.labels.count(),
        })


class ProjectMemberViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectMemberSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        project_id = self.kwargs.get('project_pk')
        return ProjectMember.objects.filter(project_id=project_id).select_related('user')

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [CanViewProject()]
        return [IsProjectCreatorOrAdmin()]

    def get_serializer_class(self):
        if self.action == 'create':
            return ProjectMemberCreateSerializer
        return ProjectMemberSerializer

    @transaction.atomic
    def create(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        user_id = serializer.validated_data['user_id']
        role = serializer.validated_data['role']
        
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return Response(
                {'error': '用户不存在'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if ProjectMember.objects.filter(project=project, user=user).exists():
            return Response(
                {'error': '该用户已在此项目中'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        member = ProjectMember.objects.create(project=project, user=user, role=role)
        return Response(
            ProjectMemberSerializer(member).data,
            status=status.HTTP_201_CREATED
        )

    @transaction.atomic
    @action(detail=False, methods=['post'])
    def batch_add(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        
        members_data = request.data.get('members', [])
        added_count = 0
        errors = []
        
        for member_data in members_data:
            try:
                user_id = member_data.get('user_id')
                role = member_data.get('role', ProjectRole.ANNOTATOR)
                
                user = User.objects.get(id=user_id)
                
                if ProjectMember.objects.filter(project=project, user=user).exists():
                    errors.append(f'用户 {user.get_full_name()} 已存在于项目中')
                    continue
                
                ProjectMember.objects.create(project=project, user=user, role=role)
                added_count += 1
            except User.DoesNotExist:
                errors.append(f'用户ID {user_id} 不存在')
            except Exception as e:
                errors.append(str(e))
        
        return Response({
            'added_count': added_count,
            'errors': errors,
        })

    @action(detail=True, methods=['post'])
    def change_role(self, request, project_pk=None, pk=None):
        member = self.get_object()
        new_role = request.data.get('role')
        
        if new_role not in dict(ProjectRole.choices):
            return Response(
                {'error': '无效的角色'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        member.role = new_role
        member.save()
        
        return Response(ProjectMemberSerializer(member).data)


class LabelViewSet(viewsets.ModelViewSet):
    serializer_class = LabelSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        project_id = self.kwargs.get('project_pk')
        return Label.objects.filter(project_id=project_id, parent__isnull=True).order_by('sort_order')

    def get_serializer_class(self):
        if self.action == 'create':
            return LabelCreateSerializer
        return LabelSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [CanViewProject()]
        return [IsProjectCreatorOrAdmin()]

    def perform_create(self, serializer):
        project = get_object_or_404(Project, pk=self.kwargs.get('project_pk'))
        serializer.save(project=project)

    @action(detail=False, methods=['get'])
    def all(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        labels = Label.objects.filter(project=project, is_active=True).order_by('sort_order')
        serializer = LabelSerializer(labels, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['post'])
    def batch_create(self, request, project_pk=None):
        project = get_object_or_404(Project, pk=project_pk)
        labels_data = request.data.get('labels', [])
        
        created_labels = []
        errors = []
        
        for label_data in labels_data:
            try:
                label = Label.objects.create(
                    project=project,
                    name=label_data.get('name'),
                    color=label_data.get('color', '#00FF00'),
                    description=label_data.get('description', ''),
                    sort_order=label_data.get('sort_order', 0),
                )
                created_labels.append(LabelSerializer(label).data)
            except Exception as e:
                errors.append(str(e))
        
        return Response({
            'created': created_labels,
            'errors': errors,
        })
