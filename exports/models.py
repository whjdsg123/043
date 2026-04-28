from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
import uuid
import os


def export_file_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    new_filename = f"{instance.id}{ext}"
    return f"exports/projects/{instance.project.id}/{new_filename}"


class ExportStatus(models.TextChoices):
    PENDING = 'pending', _('待处理')
    PROCESSING = 'processing', _('处理中')
    COMPLETED = 'completed', _('已完成')
    FAILED = 'failed', _('失败')


class ExportFormat(models.TextChoices):
    COCO = 'coco', _('COCO格式')
    YOLO = 'yolo', _('YOLO格式')
    VOC = 'voc', _('Pascal VOC格式')


class Export(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='exports',
        verbose_name='所属项目'
    )
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='exports',
        verbose_name='创建者'
    )
    
    name = models.CharField(max_length=200, verbose_name='导出名称')
    description = models.TextField(blank=True, verbose_name='描述')
    
    format = models.CharField(
        max_length=20,
        choices=ExportFormat.choices,
        default=ExportFormat.COCO,
        verbose_name='导出格式'
    )
    status = models.CharField(
        max_length=20,
        choices=ExportStatus.choices,
        default=ExportStatus.PENDING,
        verbose_name='状态'
    )
    
    include_images = models.BooleanField(default=False, verbose_name='包含影像文件')
    include_thumbnails = models.BooleanField(default=True, verbose_name='包含缩略图')
    
    export_settings = models.JSONField(
        default=dict,
        verbose_name='导出设置',
        help_text='格式特定的导出选项'
    )
    
    filters = models.JSONField(
        default=dict,
        verbose_name='筛选条件',
        help_text='用于筛选要导出的影像和标注'
    )
    
    total_images = models.IntegerField(default=0, verbose_name='总影像数')
    exported_images = models.IntegerField(default=0, verbose_name='已导出影像数')
    total_annotations = models.IntegerField(default=0, verbose_name='总标注数')
    exported_annotations = models.IntegerField(default=0, verbose_name='已导出标注数')
    
    file = models.FileField(
        upload_to=export_file_path,
        null=True,
        blank=True,
        verbose_name='导出文件'
    )
    file_size = models.BigIntegerField(default=0, verbose_name='文件大小(字节)')
    
    error_message = models.TextField(blank=True, verbose_name='错误信息')
    
    started_at = models.DateTimeField(null=True, blank=True, verbose_name='开始时间')
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name='完成时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    
    expires_at = models.DateTimeField(null=True, blank=True, verbose_name='过期时间')

    class Meta:
        db_table = 'exports'
        verbose_name = '导出任务'
        verbose_name_plural = '导出任务管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project']),
            models.Index(fields=['creator']),
            models.Index(fields=['format']),
            models.Index(fields=['status']),
            models.Index(fields=['created_at']),
            models.Index(fields=['expires_at']),
        ]

    def __str__(self):
        return f'{self.name} - {self.get_format_display()}'

    def get_format_display(self):
        return dict(ExportFormat.choices).get(self.format, self.format)

    def get_status_display(self):
        return dict(ExportStatus.choices).get(self.status, self.status)

    @property
    def file_size_mb(self):
        return round(self.file_size / (1024 * 1024), 2) if self.file_size > 0 else 0

    @property
    def progress(self):
        if self.total_images == 0:
            return 0.0
        return round((self.exported_images / self.total_images) * 100, 2)
