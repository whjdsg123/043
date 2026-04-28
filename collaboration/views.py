from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import (
    CollaborationSession,
    SessionParticipant,
    SessionParticipantRole,
    OperationLog,
    CollaborationLock,
    CollaborationMessage,
    SessionState,
)
from .serializers import (
    CollaborationSessionSerializer,
    CollaborationSessionCreateSerializer,
    SessionParticipantSerializer,
    OperationLogSerializer,
    CollaborationLockSerializer,
    CollaborationMessageSerializer,
    SessionStateSerializer,
)
from projects.models import Project
from projects.permissions import IsProjectMember, CanViewProject


class CollaborationSessionViewSet(viewsets.ModelViewSet):
    serializer_class = CollaborationSessionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = CollaborationSession.objects.select_related(
            'project', 'image', 'created_by'
        )
        
        project_id = self.kwargs.get('project_pk')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        image_id = self.request.query_params.get('image_id')
        if image_id:
            queryset = queryset.filter(image_id=image_id)
        
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')
        
        user = self.request.user
        if not user.is_admin:
            queryset = queryset.filter(
                Q(is_public=True) |
                Q(participants=user) |
                Q(project__creator=user) |
                Q(created_by=user)
            ).distinct()
        
        return queryset.order_by('-created_at')

    def get_serializer_class(self):
        if self.action == 'create':
            return CollaborationSessionCreateSerializer
        return CollaborationSessionSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'join', 'leave']:
            return [permissions.IsAuthenticated()]
        return [permissions.IsAuthenticated()]

    @transaction.atomic
    def create(self, request, project_pk=None, *args, **kwargs):
        project = get_object_or_404(Project, pk=project_pk)
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        session = CollaborationSession.objects.create(
            project=project,
            created_by=request.user,
            **serializer.validated_data
        )
        
        participant = SessionParticipant.objects.create(
            session=session,
            user=request.user,
            role=SessionParticipantRole.OWNER,
            is_connected=False
        )
        
        SessionState.objects.create(session=session)
        
        return Response(
            CollaborationSessionSerializer(session, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def join(self, request, project_pk=None, pk=None):
        session = self.get_object()
        
        if not session.is_active:
            return Response(
                {'error': '会话已结束'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if session.participant_records.filter(is_connected=True).count() >= session.max_participants:
            return Response(
                {'error': '会话人数已达上限'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        participant, created = SessionParticipant.objects.get_or_create(
            session=session,
            user=request.user,
            defaults={
                'role': SessionParticipantRole.EDITOR if created else None,
                'is_connected': False
            }
        )
        
        if not created and participant.is_connected:
            return Response(
                {'error': '用户已在会话中'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        participant.is_connected = True
        participant.last_ping = timezone.now()
        participant.save()
        
        return Response(SessionParticipantSerializer(participant).data)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def leave(self, request, project_pk=None, pk=None):
        session = self.get_object()
        
        try:
            participant = session.participant_records.get(
                user=request.user,
                is_connected=True
            )
        except SessionParticipant.DoesNotExist:
            return Response(
                {'error': '用户未在此会话中'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        participant.is_connected = False
        participant.left_at = timezone.now()
        participant.save()
        
        active_participants = session.participant_records.filter(is_connected=True).count()
        if active_participants == 0:
            session.is_active = False
            session.ended_at = timezone.now()
            session.save()
        
        return Response({'status': 'left', 'session_active': session.is_active})

    @action(detail=True, methods=['get'])
    def participants(self, request, project_pk=None, pk=None):
        session = self.get_object()
        participants = session.participant_records.select_related('user')
        
        return Response({
            'total': participants.count(),
            'active': participants.filter(is_connected=True).count(),
            'participants': SessionParticipantSerializer(participants, many=True).data
        })

    @action(detail=True, methods=['get'])
    def operations(self, request, project_pk=None, pk=None):
        session = self.get_object()
        
        operations = OperationLog.objects.filter(
            session=session
        ).select_related('user', 'participant').order_by('timestamp')
        
        after_id = request.query_params.get('after')
        if after_id:
            try:
                after_op = OperationLog.objects.get(id=after_id)
                operations = operations.filter(timestamp__gt=after_op.timestamp)
            except OperationLog.DoesNotExist:
                pass
        
        limit = request.query_params.get('limit', 100)
        try:
            limit = int(limit)
            operations = operations[:limit]
        except ValueError:
            pass
        
        return Response(OperationLogSerializer(operations, many=True).data)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def end(self, request, project_pk=None, pk=None):
        session = self.get_object()
        
        if session.created_by != request.user and not request.user.is_admin:
            return Response(
                {'error': '只有会话创建者或管理员可以结束会话'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        session.is_active = False
        session.ended_at = timezone.now()
        session.save()
        
        session.participant_records.filter(is_connected=True).update(
            is_connected=False,
            left_at=timezone.now()
        )
        
        return Response({'status': 'ended'})

    @action(detail=True, methods=['get'])
    def state(self, request, project_pk=None, pk=None):
        session = self.get_object()
        
        try:
            state = session.state
        except SessionState.DoesNotExist:
            state = SessionState.objects.create(session=session)
        
        return Response(SessionStateSerializer(state).data)

    @action(detail=True, methods=['put'])
    @transaction.atomic
    def update_state(self, request, project_pk=None, pk=None):
        session = self.get_object()
        
        state, _ = SessionState.objects.get_or_create(session=session)
        
        serializer = SessionStateSerializer(state, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(last_synced_at=timezone.now())
        
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def send_message(self, request, project_pk=None, pk=None):
        session = self.get_object()
        
        try:
            participant = session.participant_records.get(user=request.user)
        except SessionParticipant.DoesNotExist:
            return Response(
                {'error': '用户未加入此会话'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        content = request.data.get('content', '').strip()
        if not content:
            return Response(
                {'error': '消息内容不能为空'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        message = CollaborationMessage.objects.create(
            session=session,
            sender=participant,
            user=request.user,
            message_type=request.data.get('message_type', 'chat'),
            content=content,
            attachments=request.data.get('attachments', [])
        )
        
        return Response(CollaborationMessageSerializer(message).data)

    @action(detail=True, methods=['get'])
    def messages(self, request, project_pk=None, pk=None):
        session = self.get_object()
        
        messages = CollaborationMessage.objects.filter(
            session=session
        ).select_related('user', 'sender').order_by('-created_at')
        
        limit = request.query_params.get('limit', 50)
        try:
            limit = int(limit)
            messages = messages[:limit]
        except ValueError:
            pass
        
        return Response(CollaborationMessageSerializer(messages, many=True).data)

    @action(detail=False, methods=['get'])
    def my_sessions(self, request):
        user = request.user
        
        sessions = CollaborationSession.objects.filter(
            Q(participants=user) |
            Q(created_by=user)
        ).distinct()
        
        is_active = request.query_params.get('is_active')
        if is_active is not None:
            sessions = sessions.filter(is_active=is_active.lower() == 'true')
        
        return Response({
            'count': sessions.count(),
            'sessions': CollaborationSessionSerializer(sessions, many=True).data
        })
