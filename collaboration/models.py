import uuid
from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
from django.utils import timezone


class CollaborationSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='collaboration_sessions',
        verbose_name='所属项目'
    )
    image = models.ForeignKey(
        'images.Image',
        on_delete=models.CASCADE,
        related_name='collaboration_sessions',
        null=True,
        blank=True,
        verbose_name='关联影像'
    )
    
    name = models.CharField(max_length=200, verbose_name='会话名称')
    description = models.TextField(blank=True, verbose_name='描述')
    
    is_active = models.BooleanField(default=True, verbose_name='是否活跃')
    is_public = models.BooleanField(default=False, verbose_name='是否公开')
    
    max_participants = models.IntegerField(default=10, verbose_name='最大参与人数')
    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through='SessionParticipant',
        through_fields=('session', 'user'),
        verbose_name='参与者'
    )
    
    session_type = models.CharField(
        max_length=50,
        default='annotation',
        verbose_name='会话类型',
        help_text='annotation, review, quality_control'
    )
    
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_sessions',
        verbose_name='创建者'
    )
    
    started_at = models.DateTimeField(default=timezone.now, verbose_name='开始时间')
    ended_at = models.DateTimeField(null=True, blank=True, verbose_name='结束时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    
    settings = models.JSONField(
        default=dict,
        verbose_name='会话设置',
        help_text='工具权限、可见性等设置'
    )

    class Meta:
        db_table = 'collaboration_sessions'
        verbose_name = '协作文档会话'
        verbose_name_plural = '协作文档会话管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project']),
            models.Index(fields=['image']),
            models.Index(fields=['is_active']),
            models.Index(fields=['started_at']),
        ]

    def __str__(self):
        return f'{self.name} - {self.project.name}'


class SessionParticipantRole(models.TextChoices):
    OWNER = 'owner', _('所有者')
    EDITOR = 'editor', _('编辑者')
    REVIEWER = 'reviewer', _('审核者')
    OBSERVER = 'observer', _('观察者')


class SessionParticipant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    session = models.ForeignKey(
        CollaborationSession,
        on_delete=models.CASCADE,
        related_name='participant_records',
        verbose_name='所属会话'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='session_participations',
        verbose_name='用户'
    )
    
    role = models.CharField(
        max_length=20,
        choices=SessionParticipantRole.choices,
        default=SessionParticipantRole.EDITOR,
        verbose_name='角色'
    )
    
    is_connected = models.BooleanField(default=False, verbose_name='是否在线')
    last_ping = models.DateTimeField(default=timezone.now, verbose_name='最后心跳时间')
    joined_at = models.DateTimeField(auto_now_add=True, verbose_name='加入时间')
    left_at = models.DateTimeField(null=True, blank=True, verbose_name='离开时间')
    
    cursor_position = models.JSONField(
        default=dict,
        verbose_name='光标位置',
        help_text='{x, y, zoom, tool}'
    )
    color = models.CharField(
        max_length=7,
        default='#007bff',
        verbose_name='光标颜色'
    )

    class Meta:
        db_table = 'session_participants'
        verbose_name = '会话参与者'
        verbose_name_plural = '会话参与者管理'
        unique_together = ['session', 'user']
        ordering = ['joined_at']
        indexes = [
            models.Index(fields=['session']),
            models.Index(fields=['user']),
            models.Index(fields=['is_connected']),
            models.Index(fields=['last_ping']),
        ]

    def __str__(self):
        return f'{self.user.email} - {self.get_role_display()}'


class OperationType(models.TextChoices):
    CREATE = 'create', _('创建')
    UPDATE = 'update', _('更新')
    DELETE = 'delete', _('删除')
    MOVE = 'move', _('移动')
    RESIZE = 'resize', _('调整大小')
    LABEL_CHANGE = 'label_change', _('标签变更')
    CURSOR_MOVE = 'cursor_move', _('光标移动')
    TOOL_CHANGE = 'tool_change', _('工具切换')
    VIEWPORT_CHANGE = 'viewport_change', _('视口变更')
    SELECT = 'select', _('选中')
    DESELECT = 'deselect', _('取消选中')
    UNDO = 'undo', _('撤销')
    REDO = 'redo', _('重做')
    COMMENT = 'comment', _('评论')


class OperationLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    session = models.ForeignKey(
        CollaborationSession,
        on_delete=models.CASCADE,
        related_name='operations',
        verbose_name='所属会话'
    )
    participant = models.ForeignKey(
        SessionParticipant,
        on_delete=models.CASCADE,
        related_name='operations',
        verbose_name='操作者'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='operations',
        verbose_name='操作用户'
    )
    
    operation_type = models.CharField(
        max_length=30,
        choices=OperationType.choices,
        verbose_name='操作类型'
    )
    
    target_type = models.CharField(
        max_length=50,
        verbose_name='目标类型',
        help_text='annotation, measurement, cursor, etc.'
    )
    target_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        verbose_name='目标ID'
    )
    
    before_state = models.JSONField(
        default=dict,
        verbose_name='操作前状态',
        help_text='用于撤销操作'
    )
    after_state = models.JSONField(
        default=dict,
        verbose_name='操作后状态'
    )
    
    metadata = models.JSONField(
        default=dict,
        verbose_name='额外元数据',
        help_text='如视口信息、工具状态等'
    )
    
    sequence = models.BigIntegerField(default=0, verbose_name='操作序号')
    timestamp = models.DateTimeField(default=timezone.now, verbose_name='操作时间')
    
    is_applied = models.BooleanField(default=True, verbose_name='是否已应用')
    is_undo = models.BooleanField(default=False, verbose_name='是否为撤销操作')
    undone_by = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reverted_operations',
        verbose_name='被哪个撤销操作回滚'
    )

    class Meta:
        db_table = 'operation_logs'
        verbose_name = '操作日志'
        verbose_name_plural = '操作日志管理'
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['session']),
            models.Index(fields=['user']),
            models.Index(fields=['target_type', 'target_id']),
            models.Index(fields=['timestamp']),
            models.Index(fields=['session', 'sequence']),
        ]

    def __str__(self):
        return f'{self.user.email} - {self.get_operation_type_display()}'


class CollaborationLock(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    session = models.ForeignKey(
        CollaborationSession,
        on_delete=models.CASCADE,
        related_name='locks',
        verbose_name='所属会话'
    )
    
    target_type = models.CharField(
        max_length=50,
        verbose_name='目标类型'
    )
    target_id = models.CharField(
        max_length=100,
        verbose_name='目标ID'
    )
    
    holder = models.ForeignKey(
        SessionParticipant,
        on_delete=models.CASCADE,
        related_name='held_locks',
        verbose_name='持有者'
    )
    
    acquired_at = models.DateTimeField(default=timezone.now, verbose_name='获取时间')
    expires_at = models.DateTimeField(verbose_name='过期时间')
    
    metadata = models.JSONField(
        default=dict,
        verbose_name='元数据'
    )

    class Meta:
        db_table = 'collaboration_locks'
        verbose_name = '协作锁'
        verbose_name_plural = '协作锁管理'
        unique_together = ['session', 'target_type', 'target_id']
        ordering = ['acquired_at']
        indexes = [
            models.Index(fields=['session']),
            models.Index(fields=['holder']),
            models.Index(fields=['expires_at']),
        ]

    def is_expired(self):
        return timezone.now() >= self.expires_at

    def __str__(self):
        return f'{self.target_type}:{self.target_id} - {self.holder.user.email}'


class MessageType(models.TextChoices):
    CHAT = 'chat', _('聊天消息')
    SYSTEM = 'system', _('系统消息')
    ANNOUNCEMENT = 'announcement', _('公告')
    REQUEST = 'request', _('请求')
    RESPONSE = 'response', _('响应')


class CollaborationMessage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    session = models.ForeignKey(
        CollaborationSession,
        on_delete=models.CASCADE,
        related_name='messages',
        verbose_name='所属会话'
    )
    sender = models.ForeignKey(
        SessionParticipant,
        on_delete=models.SET_NULL,
        null=True,
        related_name='sent_messages',
        verbose_name='发送者'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='collaboration_messages',
        verbose_name='发送用户'
    )
    
    message_type = models.CharField(
        max_length=20,
        choices=MessageType.choices,
        default=MessageType.CHAT,
        verbose_name='消息类型'
    )
    
    content = models.TextField(verbose_name='消息内容')
    
    mentioned_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through='MessageMention',
        through_fields=('message', 'user'),
        verbose_name='提及用户'
    )
    
    attachments = models.JSONField(
        default=list,
        verbose_name='附件',
        help_text='[{type, id, url}]'
    )
    
    is_read = models.BooleanField(default=False, verbose_name='是否已读')
    read_at = models.DateTimeField(null=True, blank=True, verbose_name='阅读时间')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='发送时间')

    class Meta:
        db_table = 'collaboration_messages'
        verbose_name = '协作消息'
        verbose_name_plural = '协作消息管理'
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['session']),
            models.Index(fields=['user']),
            models.Index(fields=['message_type']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.user.email}: {self.content[:50]}'


class MessageMention(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    message = models.ForeignKey(
        CollaborationMessage,
        on_delete=models.CASCADE,
        verbose_name='消息'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        verbose_name='被提及用户'
    )
    
    is_read = models.BooleanField(default=False, verbose_name='是否已读')
    read_at = models.DateTimeField(null=True, blank=True, verbose_name='阅读时间')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'message_mentions'
        verbose_name = '消息提及'
        verbose_name_plural = '消息提及管理'
        unique_together = ['message', 'user']


class SessionState(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    session = models.OneToOneField(
        CollaborationSession,
        on_delete=models.CASCADE,
        related_name='state',
        verbose_name='所属会话'
    )
    
    annotations = models.JSONField(
        default=dict,
        verbose_name='标注状态',
        help_text='{annotation_id: {state, last_modified_by, modified_at}}'
    )
    
    tool_settings = models.JSONField(
        default=dict,
        verbose_name='工具设置',
        help_text='{tool_name: {settings}}'
    )
    
    viewport = models.JSONField(
        default=dict,
        verbose_name='视口状态',
        help_text='{center_x, center_y, zoom, rotation, window_level, window_width}'
    )
    
    active_tool = models.CharField(
        max_length=50,
        default='select',
        verbose_name='当前工具'
    )
    
    selected_annotations = models.JSONField(
        default=list,
        verbose_name='选中的标注ID列表'
    )
    
    last_synced_at = models.DateTimeField(default=timezone.now, verbose_name='最后同步时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'session_states'
        verbose_name = '会话状态'
        verbose_name_plural = '会话状态管理'

    def __str__(self):
        return f'State for {self.session.name}'
