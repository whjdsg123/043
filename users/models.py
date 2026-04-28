from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils.translation import gettext_lazy as _


class UserRole(models.TextChoices):
    ADMIN = 'admin', _('系统管理员')
    PROJECT_CREATOR = 'creator', _('项目创建者')
    ANNOTATOR = 'annotator', _('标注员')
    REVIEWER = 'reviewer', _('审核员')


class CustomUserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('The Email field must be set')
        email = self.normalize_email(email)
        extra_fields.setdefault('is_active', True)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', UserRole.ADMIN)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None
    email = models.EmailField(_('email address'), unique=True)
    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.ANNOTATOR,
        verbose_name='用户角色'
    )
    phone = models.CharField(max_length=20, blank=True, verbose_name='联系电话')
    organization = models.CharField(max_length=100, blank=True, verbose_name='所属机构')
    avatar = models.ImageField(upload_to='avatars/', null=True, blank=True, verbose_name='头像')
    
    total_annotations = models.IntegerField(default=0, verbose_name='总标注数量')
    total_reviews = models.IntegerField(default=0, verbose_name='总审核数量')
    accuracy_rate = models.FloatField(default=0.0, verbose_name='准确率')
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    objects = CustomUserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    class Meta:
        db_table = 'users'
        verbose_name = '用户'
        verbose_name_plural = '用户管理'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_full_name()} ({self.get_role_display()})'

    @property
    def is_admin(self):
        return self.role == UserRole.ADMIN

    @property
    def is_project_creator(self):
        return self.role == UserRole.PROJECT_CREATOR or self.is_admin

    @property
    def is_annotator(self):
        return self.role == UserRole.ANNOTATOR or self.is_admin

    @property
    def is_reviewer(self):
        return self.role == UserRole.REVIEWER or self.is_admin
