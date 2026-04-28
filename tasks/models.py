from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
import uuid


class TaskType(models.TextChoices):
    ANNOTATION = 'annotation', _('标注任务')
    REVIEW = 'review', _('审核任务')
    QUALITY_CONTROL = 'quality_control', _('质控任务')


class TaskPriority(models.TextChoices):
    HIGH = 'high', _('高')
    MEDIUM = 'medium', _('中')
    LOW = 'low', _('低')


class TaskStatus(models.TextChoices):
    PENDING = 'pending', _('待分配')
    ASSIGNED = 'assigned', _('已分配')
    IN_PROGRESS = 'in_progress', _('进行中')
    PAUSED = 'paused', _('已暂停')
    COMPLETED = 'completed', _('已完成')
    APPROVED = 'approved', _('已通过')
    REJECTED = 'rejected', _('已退回')
    CANCELLED = 'cancelled', _('已取消')
    ARBITRATION = 'arbitration', _('仲裁中')


class AssignmentStrategy(models.TextChoices):
    MANUAL = 'manual', _('手动分配')
    ROUND_ROBIN = 'round_robin', _('轮询分配')
    LOAD_BALANCE = 'load_balance', _('负载均衡')
    SKILL_BASED = 'skill_based', _('技能匹配')


class Task(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='tasks',
        verbose_name='所属项目'
    )
    image = models.ForeignKey(
        'images.Image',
        on_delete=models.CASCADE,
        related_name='tasks',
        verbose_name='关联影像'
    )
    
    type = models.CharField(
        max_length=30,
        choices=TaskType.choices,
        default=TaskType.ANNOTATION,
        verbose_name='任务类型'
    )
    priority = models.CharField(
        max_length=20,
        choices=TaskPriority.choices,
        default=TaskPriority.MEDIUM,
        verbose_name='优先级'
    )
    status = models.CharField(
        max_length=20,
        choices=TaskStatus.choices,
        default=TaskStatus.PENDING,
        verbose_name='任务状态'
    )
    
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_tasks',
        verbose_name='被分配人'
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_tasks',
        verbose_name='创建人'
    )
    
    assignment_strategy = models.CharField(
        max_length=30,
        choices=AssignmentStrategy.choices,
        default=AssignmentStrategy.MANUAL,
        verbose_name='分配策略'
    )
    
    title = models.CharField(max_length=200, verbose_name='任务标题')
    description = models.TextField(blank=True, verbose_name='任务描述')
    instructions = models.TextField(blank=True, verbose_name='标注说明')
    
    required_annotation_types = models.JSONField(
        default=list,
        verbose_name='要求的标注类型',
        help_text='例如: ["rectangle", "polygon"]'
    )
    min_annotations = models.IntegerField(default=1, verbose_name='最少标注数量')
    max_annotations = models.IntegerField(null=True, blank=True, verbose_name='最多标注数量')
    
    estimated_duration = models.IntegerField(null=True, blank=True, verbose_name='预计时长(分钟)')
    
    started_at = models.DateTimeField(null=True, blank=True, verbose_name='开始时间')
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name='完成时间')
    due_date = models.DateTimeField(null=True, blank=True, verbose_name='截止日期')
    
    progress = models.FloatField(default=0.0, verbose_name='进度(0-100)')
    annotation_count = models.IntegerField(default=0, verbose_name='已标注数量')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    
    parent_task = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sub_tasks',
        verbose_name='父任务'
    )

    class Meta:
        db_table = 'tasks'
        verbose_name = '任务'
        verbose_name_plural = '任务管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project']),
            models.Index(fields=['image']),
            models.Index(fields=['assignee']),
            models.Index(fields=['type']),
            models.Index(fields=['status']),
            models.Index(fields=['priority']),
            models.Index(fields=['due_date']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.title} - {self.get_status_display()}'

    def get_type_display(self):
        return dict(TaskType.choices).get(self.type, self.type)

    def get_priority_display(self):
        return dict(TaskPriority.choices).get(self.priority, self.priority)

    def get_status_display(self):
        return dict(TaskStatus.choices).get(self.status, self.status)

    def get_assignment_strategy_display(self):
        return dict(AssignmentStrategy.choices).get(self.assignment_strategy, self.assignment_strategy)

    def update_progress(self, progress=None):
        if progress is not None:
            self.progress = min(max(progress, 0), 100)
        else:
            if self.min_annotations > 0:
                self.progress = min((self.annotation_count / self.min_annotations) * 100, 100)
        
        if self.progress >= 100:
            if self.status == TaskStatus.IN_PROGRESS:
                self.status = TaskStatus.COMPLETED
        
        self.save()


class TaskAssignmentHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name='assignment_history',
        verbose_name='任务'
    )
    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='task_assignments_from',
        verbose_name='原分配人'
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='task_assignments_to',
        verbose_name='新分配人'
    )
    
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='task_assignments_made',
        verbose_name='操作人'
    )
    
    reason = models.TextField(blank=True, verbose_name='分配原因')
    strategy = models.CharField(
        max_length=30,
        choices=AssignmentStrategy.choices,
        default=AssignmentStrategy.MANUAL,
        verbose_name='分配策略'
    )
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='分配时间')

    class Meta:
        db_table = 'task_assignment_history'
        verbose_name = '任务分配历史'
        verbose_name_plural = '任务分配历史'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['task']),
            models.Index(fields=['to_user']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.task} - {self.to_user}'


class TaskStatusHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name='status_history',
        verbose_name='任务'
    )
    from_status = models.CharField(
        max_length=20,
        choices=TaskStatus.choices,
        blank=True,
        verbose_name='原状态'
    )
    to_status = models.CharField(
        max_length=20,
        choices=TaskStatus.choices,
        verbose_name='新状态'
    )
    
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='task_status_changes',
        verbose_name='操作人'
    )
    
    comment = models.TextField(blank=True, verbose_name='备注')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='变更时间')

    class Meta:
        db_table = 'task_status_history'
        verbose_name = '任务状态历史'
        verbose_name_plural = '任务状态历史'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['task']),
            models.Index(fields=['to_status']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.task}: {self.from_status} -> {self.to_status}'


class TaskComment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name='comments',
        verbose_name='任务'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='task_comments',
        verbose_name='评论人'
    )
    
    content = models.TextField(verbose_name='评论内容')
    
    is_internal = models.BooleanField(default=False, verbose_name='是否内部评论')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='评论时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'task_comments'
        verbose_name = '任务评论'
        verbose_name_plural = '任务评论'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['task']),
            models.Index(fields=['user']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.task} - {self.content[:50]}'


class UserWorkload(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='workload',
        verbose_name='用户'
    )
    
    total_assigned = models.IntegerField(default=0, verbose_name='总分配任务数')
    total_completed = models.IntegerField(default=0, verbose_name='总完成任务数')
    total_approved = models.IntegerField(default=0, verbose_name='总通过任务数')
    total_rejected = models.IntegerField(default=0, verbose_name='总退回任务数')
    
    current_pending = models.IntegerField(default=0, verbose_name='当前待处理')
    current_in_progress = models.IntegerField(default=0, verbose_name='当前进行中')
    
    average_annotation_time = models.FloatField(default=0.0, verbose_name='平均标注时间(分钟)')
    average_review_time = models.FloatField(default=0.0, verbose_name='平均审核时间(分钟)')
    
    accuracy_rate = models.FloatField(default=0.0, verbose_name='准确率')
    efficiency_score = models.FloatField(default=0.0, verbose_name='效率评分')
    
    last_work_at = models.DateTimeField(null=True, blank=True, verbose_name='最后工作时间')
    
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'user_workloads'
        verbose_name = '用户工作量'
        verbose_name_plural = '用户工作量'
        indexes = [
            models.Index(fields=['user']),
            models.Index(fields=['accuracy_rate']),
            models.Index(fields=['efficiency_score']),
        ]

    def __str__(self):
        return f'{self.user} - 工作量'
