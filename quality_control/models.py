from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
import uuid


class QCPool(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200, verbose_name='质控图库名称')
    description = models.TextField(blank=True, verbose_name='描述')
    
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='qc_pools',
        verbose_name='创建者'
    )
    
    is_public = models.BooleanField(default=False, verbose_name='是否公开')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'qc_pools'
        verbose_name = '质控图库'
        verbose_name_plural = '质控图库'
        ordering = ['-created_at']

    def __str__(self):
        return self.name


class QCImage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    qc_pool = models.ForeignKey(
        QCPool,
        on_delete=models.CASCADE,
        related_name='qc_images',
        verbose_name='所属质控图库'
    )
    image = models.OneToOneField(
        'images.Image',
        on_delete=models.CASCADE,
        related_name='qc_image',
        verbose_name='关联影像'
    )
    
    name = models.CharField(max_length=200, verbose_name='质控图名称')
    description = models.TextField(blank=True, verbose_name='描述')
    
    standard_annotations = models.JSONField(
        verbose_name='标准标注答案',
        help_text='JSON格式的标准标注数据，用于对比评估'
    )
    
    difficulty = models.CharField(
        max_length=20,
        choices=[
            ('easy', '简单'),
            ('medium', '中等'),
            ('hard', '困难'),
        ],
        default='medium',
        verbose_name='难度等级'
    )
    
    tolerance_threshold = models.FloatField(
        default=0.9,
        verbose_name='容差阈值',
        help_text='标注匹配率低于此值视为不合格'
    )
    
    tags = models.JSONField(default=list, verbose_name='标签')
    usage_count = models.IntegerField(default=0, verbose_name='使用次数')
    
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'qc_images'
        verbose_name = '质控图'
        verbose_name_plural = '质控图'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['qc_pool']),
            models.Index(fields=['difficulty']),
            models.Index(fields=['is_active']),
        ]

    def __str__(self):
        return self.name


class QCAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    qc_image = models.ForeignKey(
        QCImage,
        on_delete=models.CASCADE,
        related_name='assignments',
        verbose_name='质控图'
    )
    task = models.OneToOneField(
        'tasks.Task',
        on_delete=models.CASCADE,
        related_name='qc_assignment',
        verbose_name='关联任务'
    )
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='qc_assignments',
        verbose_name='所属项目'
    )
    
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='qc_assignments',
        verbose_name='被考核人'
    )
    
    is_evaluated = models.BooleanField(default=False, verbose_name='是否已评估')
    passed = models.BooleanField(null=True, blank=True, verbose_name='是否通过')
    match_score = models.FloatField(null=True, blank=True, verbose_name='匹配分数(0-1)')
    
    user_annotation = models.JSONField(null=True, blank=True, verbose_name='用户标注')
    evaluation_details = models.JSONField(null=True, blank=True, verbose_name='评估详情')
    
    assigned_at = models.DateTimeField(auto_now_add=True, verbose_name='分配时间')
    evaluated_at = models.DateTimeField(null=True, blank=True, verbose_name='评估时间')

    class Meta:
        db_table = 'qc_assignments'
        verbose_name = '质控分配'
        verbose_name_plural = '质控分配'
        ordering = ['-assigned_at']
        indexes = [
            models.Index(fields=['project']),
            models.Index(fields=['assignee']),
            models.Index(fields=['is_evaluated']),
            models.Index(fields=['passed']),
        ]

    def __str__(self):
        return f'{self.qc_image.name} - {self.assignee}'


class QCStatistics(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='qc_statistics',
        verbose_name='用户'
    )
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='qc_statistics',
        null=True,
        blank=True,
        verbose_name='项目'
    )
    
    total_qc_tasks = models.IntegerField(default=0, verbose_name='总质控任务数')
    passed_qc_tasks = models.IntegerField(default=0, verbose_name='通过数')
    failed_qc_tasks = models.IntegerField(default=0, verbose_name='不通过数')
    
    average_score = models.FloatField(default=0.0, verbose_name='平均分数')
    best_score = models.FloatField(default=0.0, verbose_name='最高分')
    worst_score = models.FloatField(default=0.0, verbose_name='最低分')
    
    by_difficulty = models.JSONField(default=dict, verbose_name='按难度统计')
    
    last_qc_at = models.DateTimeField(null=True, blank=True, verbose_name='最后质控时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'qc_statistics'
        verbose_name = '质控统计'
        verbose_name_plural = '质控统计'
        unique_together = ['user', 'project']
        indexes = [
            models.Index(fields=['user']),
            models.Index(fields=['project']),
            models.Index(fields=['average_score']),
        ]

    def __str__(self):
        return f'{self.user} - 质控统计'


class QCEvaluationHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    qc_assignment = models.ForeignKey(
        QCAssignment,
        on_delete=models.CASCADE,
        related_name='evaluation_history',
        verbose_name='质控分配'
    )
    evaluator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='qc_evaluations',
        verbose_name='评估人'
    )
    
    match_score = models.FloatField(verbose_name='匹配分数')
    passed = models.BooleanField(verbose_name='是否通过')
    
    annotation_comparison = models.JSONField(
        verbose_name='标注对比详情',
        help_text='包含每个标注的匹配情况'
    )
    
    comments = models.TextField(blank=True, verbose_name='评估备注')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='评估时间')

    class Meta:
        db_table = 'qc_evaluation_history'
        verbose_name = '质控评估历史'
        verbose_name_plural = '质控评估历史'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.qc_assignment} - {self.match_score}'
