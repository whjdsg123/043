from django.contrib import admin
from .models import Project, ProjectMember, Label, ProjectSetting


class ProjectMemberInline(admin.TabularInline):
    model = ProjectMember
    extra = 0
    fields = ['user', 'role', 'assigned_count', 'completed_count', 'accuracy_rate', 'joined_at']
    readonly_fields = ['assigned_count', 'completed_count', 'accuracy_rate', 'joined_at']


class LabelInline(admin.TabularInline):
    model = Label
    extra = 0
    fields = ['name', 'color', 'parent', 'sort_order', 'is_active']


class ProjectSettingInline(admin.StackedInline):
    model = ProjectSetting
    can_delete = False
    verbose_name_plural = '项目设置'


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ['name', 'creator', 'status', 'image_count', 'annotation_count', 'completed_count', 'created_at']
    list_filter = ['status', 'created_at', 'updated_at']
    search_fields = ['name', 'description']
    readonly_fields = ['id', 'created_at', 'updated_at', 'image_count', 'annotation_count', 'completed_count']
    fieldsets = (
        (None, {'fields': ('id', 'name', 'description', 'creator', 'status')}),
        ('配置', {'fields': ('allowed_annotation_types', 'enable_review', 'enable_quality_control', 'quality_control_ratio', 'enable_arbitration', 'arbitration_threshold')}),
        ('统计', {'fields': ('image_count', 'annotation_count', 'completed_count')}),
        ('时间', {'fields': ('deadline', 'created_at', 'updated_at')}),
    )
    inlines = [ProjectMemberInline, LabelInline, ProjectSettingInline]
    date_hierarchy = 'created_at'

    def save_model(self, request, obj, form, change):
        if not change:
            obj.creator = request.user
        super().save_model(request, obj, form, change)


@admin.register(ProjectMember)
class ProjectMemberAdmin(admin.ModelAdmin):
    list_display = ['project', 'user', 'role', 'assigned_count', 'completed_count', 'accuracy_rate', 'joined_at']
    list_filter = ['role', 'joined_at']
    search_fields = ['project__name', 'user__email', 'user__first_name', 'user__last_name']
    readonly_fields = ['joined_at', 'last_active_at']
    raw_id_fields = ['project', 'user']


@admin.register(Label)
class LabelAdmin(admin.ModelAdmin):
    list_display = ['name', 'project', 'color', 'parent', 'sort_order', 'is_active']
    list_filter = ['is_active', 'project']
    search_fields = ['name', 'description']
    raw_id_fields = ['project', 'parent']
    list_editable = ['sort_order', 'is_active']


@admin.register(ProjectSetting)
class ProjectSettingAdmin(admin.ModelAdmin):
    list_display = ['project', 'default_window_level', 'default_window_width', 'enable_measurement', 'measurement_unit']
    list_filter = ['enable_measurement', 'measurement_unit']
    search_fields = ['project__name']
    raw_id_fields = ['project']
