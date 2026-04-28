from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
import uuid
import json


class AuditLogAction(models.TextChoices):
    LOGIN = 'login', _('登录')
    LOGOUT = 'logout', _('登出')
    LOGIN_FAILED = 'login_failed', _('登录失败')
    
    PROJECT_CREATE = 'project_create', _('创建项目')
    PROJECT_UPDATE = 'project_update', _('更新项目')
    PROJECT_DELETE = 'project_delete', _('删除项目')
    PROJECT_ARCHIVE = 'project_archive', _('归档项目')
    PROJECT_MEMBER_ADD = 'project_member_add', _('添加项目成员')
    PROJECT_MEMBER_REMOVE = 'project_member_remove', _('移除项目成员')
    PROJECT_MEMBER_UPDATE = 'project_member_update', _('更新项目成员')
    
    IMAGE_UPLOAD = 'image_upload', _('上传影像')
    IMAGE_DELETE = 'image_delete', _('删除影像')
    IMAGE_UPDATE = 'image_update', _('更新影像')
    IMAGE_BATCH_UPLOAD = 'image_batch_upload', _('批量上传影像')
    
    ANNOTATION_CREATE = 'annotation_create', _('创建标注')
    ANNOTATION_UPDATE = 'annotation_update', _('更新标注')
    ANNOTATION_DELETE = 'annotation_delete', _('删除标注')
    ANNOTATION_SUBMIT = 'annotation_submit', _('提交标注')
    ANNOTATION_VERSION_CREATE = 'annotation_version_create', _('创建标注版本')
    
    REVIEW_CREATE = 'review_create', _('创建审核')
    REVIEW_APPROVE = 'review_approve', _('审核通过')
    REVIEW_REJECT = 'review_reject', _('审核拒绝')
    REVIEW_COMMENT = 'review_comment', _('审核评论')
    
    TASK_ASSIGN = 'task_assign', _('分配任务')
    TASK_REASSIGN = 'task_reassign', _('重新分配任务')
    TASK_COMPLETE = 'task_complete', _('完成任务')
    
    QC_CHECK_PASS = 'qc_check_pass', _('质控检查通过')
    QC_CHECK_FAIL = 'qc_check_fail', _('质控检查不通过')
    QC_INSERT = 'qc_insert', _('插入质控图')
    
    ARBITRATION_CREATE = 'arbitration_create', _('创建仲裁')
    ARBITRATION_RESOLVE = 'arbitration_resolve', _('解决仲裁')
    
    EXPORT_COCO = 'export_coco', _('导出COCO格式')
    EXPORT_YOLO = 'export_yolo', _('导出YOLO格式')
    
    SETTINGS_UPDATE = 'settings_update', _('更新设置')
    USER_UPDATE = 'user_update', _('更新用户')
    USER_DEACTIVATE = 'user_deactivate', _('停用用户')
    USER_ACTIVATE = 'user_activate', _('激活用户')
    
    VIEW_IMAGE = 'view_image', _('查看影像')
    VIEW_ANNOTATION = 'view_annotation', _('查看标注')
    
    SYSTEM_ERROR = 'system_error', _('系统错误')
    OTHER = 'other', _('其他')


class AuditLogCategory(models.TextChoices):
    AUTHENTICATION = 'authentication', _('认证')
    PROJECT = 'project', _('项目管理')
    IMAGE = 'image', _('影像管理')
    ANNOTATION = 'annotation', _('标注操作')
    REVIEW = 'review', _('审核操作')
    TASK = 'task', _('任务管理')
    QUALITY_CONTROL = 'quality_control', _('质控操作')
    ARBITRATION = 'arbitration', _('仲裁操作')
    EXPORT = 'export', _('数据导出')
    SYSTEM = 'system', _('系统操作')
    VIEW = 'view', _('查看操作')


ACTION_TO_CATEGORY = {
    AuditLogAction.LOGIN: AuditLogCategory.AUTHENTICATION,
    AuditLogAction.LOGOUT: AuditLogCategory.AUTHENTICATION,
    AuditLogAction.LOGIN_FAILED: AuditLogCategory.AUTHENTICATION,
    
    AuditLogAction.PROJECT_CREATE: AuditLogCategory.PROJECT,
    AuditLogAction.PROJECT_UPDATE: AuditLogCategory.PROJECT,
    AuditLogAction.PROJECT_DELETE: AuditLogCategory.PROJECT,
    AuditLogAction.PROJECT_ARCHIVE: AuditLogCategory.PROJECT,
    AuditLogAction.PROJECT_MEMBER_ADD: AuditLogCategory.PROJECT,
    AuditLogAction.PROJECT_MEMBER_REMOVE: AuditLogCategory.PROJECT,
    AuditLogAction.PROJECT_MEMBER_UPDATE: AuditLogCategory.PROJECT,
    
    AuditLogAction.IMAGE_UPLOAD: AuditLogCategory.IMAGE,
    AuditLogAction.IMAGE_DELETE: AuditLogCategory.IMAGE,
    AuditLogAction.IMAGE_UPDATE: AuditLogCategory.IMAGE,
    AuditLogAction.IMAGE_BATCH_UPLOAD: AuditLogCategory.IMAGE,
    
    AuditLogAction.ANNOTATION_CREATE: AuditLogCategory.ANNOTATION,
    AuditLogAction.ANNOTATION_UPDATE: AuditLogCategory.ANNOTATION,
    AuditLogAction.ANNOTATION_DELETE: AuditLogCategory.ANNOTATION,
    AuditLogAction.ANNOTATION_SUBMIT: AuditLogCategory.ANNOTATION,
    AuditLogAction.ANNOTATION_VERSION_CREATE: AuditLogCategory.ANNOTATION,
    
    AuditLogAction.REVIEW_CREATE: AuditLogCategory.REVIEW,
    AuditLogAction.REVIEW_APPROVE: AuditLogCategory.REVIEW,
    AuditLogAction.REVIEW_REJECT: AuditLogCategory.REVIEW,
    AuditLogAction.REVIEW_COMMENT: AuditLogCategory.REVIEW,
    
    AuditLogAction.TASK_ASSIGN: AuditLogCategory.TASK,
    AuditLogAction.TASK_REASSIGN: AuditLogCategory.TASK,
    AuditLogAction.TASK_COMPLETE: AuditLogCategory.TASK,
    
    AuditLogAction.QC_CHECK_PASS: AuditLogCategory.QUALITY_CONTROL,
    AuditLogAction.QC_CHECK_FAIL: AuditLogCategory.QUALITY_CONTROL,
    AuditLogAction.QC_INSERT: AuditLogCategory.QUALITY_CONTROL,
    
    AuditLogAction.ARBITRATION_CREATE: AuditLogCategory.ARBITRATION,
    AuditLogAction.ARBITRATION_RESOLVE: AuditLogCategory.ARBITRATION,
    
    AuditLogAction.EXPORT_COCO: AuditLogCategory.EXPORT,
    AuditLogAction.EXPORT_YOLO: AuditLogCategory.EXPORT,
    
    AuditLogAction.SETTINGS_UPDATE: AuditLogCategory.SYSTEM,
    AuditLogAction.USER_UPDATE: AuditLogCategory.SYSTEM,
    AuditLogAction.USER_DEACTIVATE: AuditLogCategory.SYSTEM,
    AuditLogAction.USER_ACTIVATE: AuditLogCategory.SYSTEM,
    
    AuditLogAction.VIEW_IMAGE: AuditLogCategory.VIEW,
    AuditLogAction.VIEW_ANNOTATION: AuditLogCategory.VIEW,
    
    AuditLogAction.SYSTEM_ERROR: AuditLogCategory.SYSTEM,
    AuditLogAction.OTHER: AuditLogCategory.SYSTEM,
}


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
        verbose_name='操作用户'
    )
    
    action = models.CharField(
        max_length=50,
        choices=AuditLogAction.choices,
        verbose_name='操作类型'
    )
    category = models.CharField(
        max_length=30,
        choices=AuditLogCategory.choices,
        verbose_name='操作分类'
    )
    
    description = models.TextField(blank=True, verbose_name='操作描述')
    details = models.JSONField(null=True, blank=True, verbose_name='详细信息')
    
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
        verbose_name='关联项目'
    )
    image = models.ForeignKey(
        'images.Image',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
        verbose_name='关联影像'
    )
    annotation = models.ForeignKey(
        'annotations.Annotation',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
        verbose_name='关联标注'
    )
    
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name='IP地址')
    user_agent = models.TextField(blank=True, verbose_name='用户代理')
    endpoint = models.CharField(max_length=255, blank=True, verbose_name='API端点')
    request_method = models.CharField(max_length=10, blank=True, verbose_name='请求方法')
    
    success = models.BooleanField(default=True, verbose_name='是否成功')
    error_message = models.TextField(blank=True, verbose_name='错误信息')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='操作时间')

    class Meta:
        db_table = 'audit_logs'
        verbose_name = '审计日志'
        verbose_name_plural = '审计日志管理'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user']),
            models.Index(fields=['action']),
            models.Index(fields=['category']),
            models.Index(fields=['project']),
            models.Index(fields=['image']),
            models.Index(fields=['success']),
            models.Index(fields=['created_at']),
            models.Index(fields=['ip_address']),
        ]

    def __str__(self):
        return f'{self.get_action_display()} - {self.created_at}'

    def save(self, *args, **kwargs):
        if not self.category and self.action:
            self.category = ACTION_TO_CATEGORY.get(self.action, AuditLogCategory.SYSTEM)
        super().save(*args, **kwargs)

    def get_action_display(self):
        return dict(AuditLogAction.choices).get(self.action, self.action)

    def get_category_display(self):
        return dict(AuditLogCategory.choices).get(self.category, self.category)


def log_action(
    action,
    user=None,
    description='',
    details=None,
    project=None,
    image=None,
    annotation=None,
    request=None,
    success=True,
    error_message=''
):
    ip_address = None
    user_agent = ''
    endpoint = ''
    request_method = ''
    
    if request:
        try:
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip_address = x_forwarded_for.split(',')[0].strip()
            else:
                ip_address = request.META.get('REMOTE_ADDR')
            
            user_agent = request.META.get('HTTP_USER_AGENT', '')[:500]
            endpoint = request.path[:255]
            request_method = request.method
        except Exception:
            pass
    
    if details is None:
        details = {}
    
    try:
        log = AuditLog.objects.create(
            action=action,
            user=user,
            description=description,
            details=details,
            project=project,
            image=image,
            annotation=annotation,
            ip_address=ip_address,
            user_agent=user_agent,
            endpoint=endpoint,
            request_method=request_method,
            success=success,
            error_message=error_message,
        )
        return log
    except Exception as e:
        print(f"Failed to create audit log: {e}")
        return None
