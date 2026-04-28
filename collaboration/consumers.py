import json
import asyncio
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.utils import timezone
from django.contrib.auth import get_user_model

from .models import (
    CollaborationSession,
    SessionParticipant,
    OperationLog,
    OperationType,
    CollaborationLock,
    CollaborationMessage,
    SessionState,
)
from .serializers import (
    SessionParticipantSerializer,
    OperationLogSerializer,
    CollaborationMessageSerializer,
    SessionStateSerializer,
)

User = get_user_model()


class CollaborationConsumer(AsyncWebsocketConsumer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.group_name = None
        self.session_id = None
        self.user = None
        self.participant = None
        self.session = None

    async def connect(self):
        self.session_id = self.scope['url_route']['kwargs']['session_id']
        self.group_name = f'collaboration_{self.session_id}'
        
        user = self.scope.get('user')
        if not user or user.is_anonymous:
            await self.close(code=401)
            return
        
        self.user = user
        
        try:
            self.session = await self._get_session(self.session_id)
            if not self.session.is_active:
                await self.close(code=403)
                return
            
            self.participant = await self._get_or_create_participant(self.session, self.user)
            
            await self._update_participant_status(self.participant, is_connected=True)
            
        except Exception as e:
            await self.close(code=404)
            return
        
        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )
        
        await self.accept()
        
        participants = await self._get_active_participants(self.session)
        await self.send_json({
            'type': 'init',
            'payload': {
                'session_id': str(self.session_id),
                'participants': [
                    {
                        'user_id': p.user.id,
                        'email': p.user.email,
                        'full_name': p.user.get_full_name() if hasattr(p.user, 'get_full_name') else '',
                        'role': p.role,
                        'color': p.color,
                        'cursor_position': p.cursor_position,
                    }
                    for p in participants
                ],
            }
        })
        
        await self.channel_layer.group_send(
            self.group_name,
            {
                'type': 'user_joined',
                'payload': {
                    'user_id': self.user.id,
                    'email': self.user.email,
                    'full_name': self.user.get_full_name() if hasattr(self.user, 'get_full_name') else '',
                    'role': self.participant.role,
                    'color': self.participant.color,
                },
                'timestamp': timezone.now().isoformat(),
            }
        )

    async def disconnect(self, close_code):
        if self.participant:
            await self._update_participant_status(self.participant, is_connected=False)
            
            await self.channel_layer.group_send(
                self.group_name,
                {
                    'type': 'user_left',
                    'payload': {
                        'user_id': self.user.id,
                        'email': self.user.email,
                    },
                    'timestamp': timezone.now().isoformat(),
                }
            )
        
        if self.group_name:
            await self.channel_layer.group_discard(
                self.group_name,
                self.channel_name
            )

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
            message_type = data.get('type')
            payload = data.get('payload', {})
            
            handlers = {
                'cursor_update': self.handle_cursor_update,
                'viewport_update': self.handle_viewport_update,
                'annotation_operation': self.handle_annotation_operation,
                'tool_change': self.handle_tool_change,
                'message': self.handle_message,
                'request_lock': self.handle_request_lock,
                'release_lock': self.handle_release_lock,
                'ping': self.handle_ping,
                'undo': self.handle_undo,
                'redo': self.handle_redo,
                'state_sync': self.handle_state_sync,
            }
            
            handler = handlers.get(message_type)
            if handler:
                await handler(payload)
            else:
                await self.send_json({
                    'type': 'error',
                    'payload': {'message': f'Unknown message type: {message_type}'}
                })
                
        except json.JSONDecodeError:
            await self.send_json({
                'type': 'error',
                'payload': {'message': 'Invalid JSON'}
            })
        except Exception as e:
            await self.send_json({
                'type': 'error',
                'payload': {'message': str(e)}
            })

    async def handle_cursor_update(self, payload):
        x = payload.get('x')
        y = payload.get('y')
        zoom = payload.get('zoom')
        tool = payload.get('tool')
        color = payload.get('color')
        
        if self.participant:
            cursor_data = {'x': x, 'y': y}
            if zoom is not None:
                cursor_data['zoom'] = zoom
            if tool:
                cursor_data['tool'] = tool
            
            await self._update_participant_cursor(self.participant, cursor_data, color)
        
        await self.channel_layer.group_send(
            self.group_name,
            {
                'type': 'cursor_update',
                'payload': {
                    'user_id': self.user.id,
                    'x': x,
                    'y': y,
                    'zoom': zoom,
                    'tool': tool,
                },
                'timestamp': timezone.now().isoformat(),
            }
        )

    async def handle_viewport_update(self, payload):
        center_x = payload.get('center_x')
        center_y = payload.get('center_y')
        zoom = payload.get('zoom')
        rotation = payload.get('rotation', 0)
        window_level = payload.get('window_level')
        window_width = payload.get('window_width')
        
        await self._update_session_state(
            self.session,
            viewport={
                'center_x': center_x,
                'center_y': center_y,
                'zoom': zoom,
                'rotation': rotation,
                'window_level': window_level,
                'window_width': window_width,
            }
        )
        
        await self.channel_layer.group_send(
            self.group_name,
            {
                'type': 'viewport_update',
                'payload': {
                    'user_id': self.user.id,
                    'center_x': center_x,
                    'center_y': center_y,
                    'zoom': zoom,
                    'rotation': rotation,
                    'window_level': window_level,
                    'window_width': window_width,
                },
                'timestamp': timezone.now().isoformat(),
            }
        )

    async def handle_annotation_operation(self, payload):
        operation = payload.get('operation')
        annotation_id = payload.get('annotation_id')
        annotation_data = payload.get('annotation_data', {})
        metadata = payload.get('metadata', {})
        
        op_type_map = {
            'create': OperationType.CREATE,
            'update': OperationType.UPDATE,
            'delete': OperationType.DELETE,
            'move': OperationType.MOVE,
            'resize': OperationType.RESIZE,
            'select': OperationType.SELECT,
        }
        
        op_type = op_type_map.get(operation)
        if op_type:
            await self._log_operation(
                self.session,
                self.participant,
                self.user,
                operation_type=op_type,
                target_type='annotation',
                target_id=annotation_id,
                after_state=annotation_data,
                metadata=metadata,
            )
        
        await self.channel_layer.group_send(
            self.group_name,
            {
                'type': 'annotation_operation',
                'payload': {
                    'user_id': self.user.id,
                    'operation': operation,
                    'annotation_id': annotation_id,
                    'annotation_data': annotation_data,
                    'metadata': metadata,
                },
                'timestamp': timezone.now().isoformat(),
            }
        )

    async def handle_tool_change(self, payload):
        tool = payload.get('tool')
        tool_settings = payload.get('tool_settings', {})
        
        await self._update_session_state(
            self.session,
            active_tool=tool,
            tool_settings=tool_settings,
        )
        
        await self.channel_layer.group_send(
            self.group_name,
            {
                'type': 'tool_change',
                'payload': {
                    'user_id': self.user.id,
                    'tool': tool,
                    'tool_settings': tool_settings,
                },
                'timestamp': timezone.now().isoformat(),
            }
        )

    async def handle_message(self, payload):
        content = payload.get('content', '')
        message_type = payload.get('message_type', 'chat')
        attachments = payload.get('attachments', [])
        
        if not content.strip():
            return
        
        message = await self._create_message(
            self.session,
            self.participant,
            self.user,
            content=content,
            message_type=message_type,
            attachments=attachments,
        )
        
        message_data = {
            'id': str(message.id),
            'user_id': self.user.id,
            'email': self.user.email,
            'full_name': self.user.get_full_name() if hasattr(self.user, 'get_full_name') else '',
            'message_type': message_type,
            'content': content,
            'attachments': attachments,
            'created_at': message.created_at.isoformat(),
        }
        
        await self.channel_layer.group_send(
            self.group_name,
            {
                'type': 'chat_message',
                'payload': message_data,
                'timestamp': timezone.now().isoformat(),
            }
        )

    async def handle_request_lock(self, payload):
        target_type = payload.get('target_type')
        target_id = payload.get('target_id')
        duration = payload.get('duration', 30)
        
        lock = await self._acquire_lock(
            self.session,
            self.participant,
            target_type,
            target_id,
            duration,
        )
        
        if lock:
            await self.send_json({
                'type': 'lock_acquired',
                'payload': {
                    'target_type': target_type,
                    'target_id': target_id,
                    'holder_id': self.user.id,
                    'acquired_at': lock.acquired_at.isoformat(),
                    'expires_at': lock.expires_at.isoformat(),
                }
            })
            
            await self.channel_layer.group_send(
                self.group_name,
                {
                    'type': 'lock_acquired',
                    'payload': {
                        'user_id': self.user.id,
                        'target_type': target_type,
                        'target_id': target_id,
                    },
                    'timestamp': timezone.now().isoformat(),
                }
            )
        else:
            await self.send_json({
                'type': 'lock_failed',
                'payload': {
                    'target_type': target_type,
                    'target_id': target_id,
                    'reason': 'already_locked',
                }
            })

    async def handle_release_lock(self, payload):
        target_type = payload.get('target_type')
        target_id = payload.get('target_id')
        
        released = await self._release_lock(
            self.session,
            self.participant,
            target_type,
            target_id,
        )
        
        if released:
            await self.channel_layer.group_send(
                self.group_name,
                {
                    'type': 'lock_released',
                    'payload': {
                        'user_id': self.user.id,
                        'target_type': target_type,
                        'target_id': target_id,
                    },
                    'timestamp': timezone.now().isoformat(),
                }
            )

    async def handle_ping(self, payload):
        if self.participant:
            await self._update_participant_ping(self.participant)
        
        await self.send_json({
            'type': 'pong',
            'payload': {'timestamp': timezone.now().isoformat()},
        })

    async def handle_undo(self, payload):
        last_op = await self._get_last_operation(self.session, self.user)
        
        if last_op:
            await self._undo_operation(last_op)
            
            await self.channel_layer.group_send(
                self.group_name,
                {
                    'type': 'undo',
                    'payload': {
                        'user_id': self.user.id,
                        'operation_id': str(last_op.id),
                        'operation_type': last_op.operation_type,
                        'before_state': last_op.before_state,
                    },
                    'timestamp': timezone.now().isoformat(),
                }
            )

    async def handle_redo(self, payload):
        pass

    async def handle_state_sync(self, payload):
        state = await self._get_session_state(self.session)
        
        if state:
            await self.send_json({
                'type': 'state_sync',
                'payload': {
                    'viewport': state.viewport,
                    'active_tool': state.active_tool,
                    'tool_settings': state.tool_settings,
                    'selected_annotations': state.selected_annotations,
                    'last_synced_at': state.last_synced_at.isoformat() if state.last_synced_at else None,
                },
                'timestamp': timezone.now().isoformat(),
            })

    async def send_json(self, data):
        await self.send(text_data=json.dumps(data, ensure_ascii=False))

    async def cursor_update(self, event):
        if event['payload'].get('user_id') != self.user.id:
            await self.send_json(event)

    async def viewport_update(self, event):
        if event['payload'].get('user_id') != self.user.id:
            await self.send_json(event)

    async def annotation_operation(self, event):
        if event['payload'].get('user_id') != self.user.id:
            await self.send_json(event)

    async def tool_change(self, event):
        if event['payload'].get('user_id') != self.user.id:
            await self.send_json(event)

    async def chat_message(self, event):
        await self.send_json(event)

    async def user_joined(self, event):
        if event['payload'].get('user_id') != self.user.id:
            await self.send_json(event)

    async def user_left(self, event):
        if event['payload'].get('user_id') != self.user.id:
            await self.send_json(event)

    async def lock_acquired(self, event):
        if event['payload'].get('user_id') != self.user.id:
            await self.send_json(event)

    async def lock_released(self, event):
        if event['payload'].get('user_id') != self.user.id:
            await self.send_json(event)

    async def undo(self, event):
        if event['payload'].get('user_id') != self.user.id:
            await self.send_json(event)

    @database_sync_to_async
    def _get_session(self, session_id):
        return CollaborationSession.objects.get(id=session_id)

    @database_sync_to_async
    def _get_or_create_participant(self, session, user):
        from .models import SessionParticipantRole
        participant, _ = SessionParticipant.objects.get_or_create(
            session=session,
            user=user,
            defaults={'role': SessionParticipantRole.EDITOR}
        )
        return participant

    @database_sync_to_async
    def _update_participant_status(self, participant, is_connected):
        participant.is_connected = is_connected
        participant.last_ping = timezone.now()
        if is_connected:
            participant.left_at = None
        else:
            participant.left_at = timezone.now()
        participant.save()

    @database_sync_to_async
    def _update_participant_cursor(self, participant, cursor_data, color=None):
        participant.cursor_position = cursor_data
        if color:
            participant.color = color
        participant.save()

    @database_sync_to_async
    def _update_participant_ping(self, participant):
        participant.last_ping = timezone.now()
        participant.save()

    @database_sync_to_async
    def _get_active_participants(self, session):
        return list(session.participant_records.select_related('user').filter(is_connected=True))

    @database_sync_to_async
    def _log_operation(self, session, participant, user, operation_type, target_type, target_id, before_state=None, after_state=None, metadata=None):
        last_seq = OperationLog.objects.filter(session=session).aggregate(
            max_seq=models.Max('sequence')
        )['max_seq'] or 0
        
        return OperationLog.objects.create(
            session=session,
            participant=participant,
            user=user,
            operation_type=operation_type,
            target_type=target_type,
            target_id=target_id,
            before_state=before_state or {},
            after_state=after_state or {},
            metadata=metadata or {},
            sequence=last_seq + 1,
        )

    @database_sync_to_async
    def _get_session_state(self, session):
        try:
            return session.state
        except SessionState.DoesNotExist:
            return SessionState.objects.create(session=session)

    @database_sync_to_async
    def _update_session_state(self, session, **kwargs):
        state, _ = SessionState.objects.get_or_create(session=session)
        for key, value in kwargs.items():
            if hasattr(state, key):
                setattr(state, key, value)
        state.last_synced_at = timezone.now()
        state.save()
        return state

    @database_sync_to_async
    def _create_message(self, session, participant, user, content, message_type='chat', attachments=None):
        return CollaborationMessage.objects.create(
            session=session,
            sender=participant,
            user=user,
            message_type=message_type,
            content=content,
            attachments=attachments or [],
        )

    @database_sync_to_async
    def _acquire_lock(self, session, participant, target_type, target_id, duration):
        from datetime import timedelta
        import uuid
        
        existing = CollaborationLock.objects.filter(
            session=session,
            target_type=target_type,
            target_id=target_id,
        ).first()
        
        if existing:
            if existing.holder == participant and not existing.is_expired():
                existing.expires_at = timezone.now() + timedelta(seconds=duration)
                existing.save()
                return existing
            elif existing.is_expired():
                existing.delete()
            else:
                return None
        
        return CollaborationLock.objects.create(
            session=session,
            target_type=target_type,
            target_id=target_id,
            holder=participant,
            expires_at=timezone.now() + timedelta(seconds=duration),
        )

    @database_sync_to_async
    def _release_lock(self, session, participant, target_type, target_id):
        lock = CollaborationLock.objects.filter(
            session=session,
            target_type=target_type,
            target_id=target_id,
            holder=participant,
        ).first()
        
        if lock:
            lock.delete()
            return True
        return False

    @database_sync_to_async
    def _get_last_operation(self, session, user):
        return OperationLog.objects.filter(
            session=session,
            user=user,
            is_undo=False,
        ).order_by('-timestamp').first()

    @database_sync_to_async
    def _undo_operation(self, operation):
        operation.is_undo = True
        operation.is_applied = False
        operation.save()
