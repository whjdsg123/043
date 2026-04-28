from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
import uuid


class ProjectStatus(models.TextChoices):
    DRAFT = 'draft', _('草稿')
    ACTIVE = 'active', _('进行中')
    PAUSED = 'paused', _('已暂停')
    COMPLETED = 'completed', _('已完成')
    ARCHIVED = 'archived', _('已归档')


class AnnotationType(models.TextChoices):
    RECTANGLE = 'rectangle', _('矩形')
    POLYGON = 'polygon', _('多边形')
    POINT = 'point', _('点标记')
    LINE = 'line', _('线段')
    ELLIPSE = 'ellipse', _('椭圆')


class ProjectRole(models.TextChoices):
    ANNOTATOR = 'annotator', _('标注员')
    REVIEWER = 'reviewer', _('审核员')


class Project(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200, verbose_name='项目名称')
    description = models.TextField(blank=True, verbose_name='项目描述')
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='created_projects',
        verbose_name='创建者'
    )
    
    status = models.CharField(
        max_length=20,
        choices=ProjectStatus.choices,
        default=ProjectStatus.DRAFT,
        verbose_name='项目状态'
    )
    
    allowed_annotation_types = models.JSONField(
        default=list,
        verbose_name='允许的标注类型',
        help_text='例如: ["rectangle", "polygon", "point"]'
    )
    
    enable_review = models.BooleanField(default=True, verbose_name='启用审核流程')
    enable_quality_control = models.BooleanField(default=True, verbose_name='启用质控考核')
    quality_control_ratio = models.FloatField(default=0.1, verbose_name='质控图比例')
    
    enable_arbitration = models.BooleanField(default=True, verbose_name='启用仲裁流程')
    arbitration_threshold = models.IntegerField(default=2, verbose_name='仲裁触发阈值', help_text='标注不一致的数量达到此值时触发仲裁')
    
    image_count = models.IntegerField(default=0, verbose_name='影像数量')
    annotation_count = models.IntegerField(default=0, verbose_name='标注数量')
    completed_count = models.IntegerField(default=0, verbose_name='已完成数量')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    deadline = models.DateTimeField(null=True, blank=True, verbose_name='截止日期')

    class Meta:
        db_table = 'projects'
        verbose_name = '项目'
        verbose_name_plural = '项目管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['creator']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return self.name

    def get_allowed_annotation_types_display(self):
        type_dict = dict(AnnotationType.choices)
        return [type_dict.get(t, t) for t in self.allowed_annotation_types]


class ProjectMember(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='members',
        verbose_name='所属项目'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='project_memberships',
        verbose_name='成员'
    )
    role = models.CharField(
        max_length=20,
        choices=ProjectRole.choices,
        default=ProjectRole.ANNOTATOR,
        verbose_name='项目角色'
    )
    
    assigned_count = models.IntegerField(default=0, verbose_name='已分配任务数')
    completed_count = models.IntegerField(default=0, verbose_name='已完成任务数')
    accuracy_rate = models.FloatField(default=0.0, verbose_name='项目内准确率')
    
    joined_at = models.DateTimeField(auto_now_add=True, verbose_name='加入时间')
    last_active_at = models.DateTimeField(null=True, blank=True, verbose_name='最后活跃时间')

    class Meta:
        db_table = 'project_members'
        verbose_name = '项目成员'
        verbose_name_plural = '项目成员管理'
        ordering = ['-joined_at']
        unique_together = ['project', 'user']
        indexes = [
            models.Index(fields=['project', 'role']),
            models.Index(fields=['user']),
        ]

    def __str__(self):
        return f'{self.user.get_full_name()} - {self.get_role_display()}'


class Label(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='labels',
        verbose_name='所属项目'
    )
    name = models.CharField(max_length=100, verbose_name='标签名称')
    color = models.CharField(max_length=7, default='#00FF00', verbose_name='标签颜色', help_text='十六进制颜色，如: #FF0000')
    description = models.TextField(blank=True, verbose_name='标签描述')
    parent = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='children',
        verbose_name='父标签'
    )
    sort_order = models.IntegerField(default=0, verbose_name='排序顺序')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'labels'
        verbose_name = '标签'
        verbose_name_plural = '标签管理'
        ordering = ['sort_order', 'name']
        unique_together = ['project', 'name']
        indexes = [
            models.Index(fields=['project']),
            models.Index(fields=['is_active']),
        ]

    def __str__(self):
        return self.name


class ProjectSetting(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name='settings',
        verbose_name='所属项目'
    )
    
    default_window_level = models.FloatField(null=True, blank=True, verbose_name='默认窗位')
    default_window_width = models.FloatField(null=True, blank=True, verbose_name='默认窗宽')
    
    enable_measurement = models.BooleanField(default=True, verbose_name='启用测量功能')
    measurement_unit = models.CharField(max_length=20, default='pixel', verbose_name='测量单位', choices=[('pixel', '像素'), ('mm', '毫米'), ('cm', '厘米')])
    
    pixel_spacing_x = models.FloatField(default=1.0, verbose_name='X方向像素间距(mm)')
    pixel_spacing_y = models.FloatField(default=1.0, verbose_name='Y方向像素间距(mm)')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'project_settings'
        verbose_name = '项目设置'
        verbose_name_plural = '项目设置'

    def __str__(self):
        return f'设置 - {self.project.name}'
