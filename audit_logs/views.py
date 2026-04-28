import csv
import io
import json
from datetime import datetime, timedelta
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone

from .models import AuditLog, AuditLogAction, AuditLogCategory, log_action
from .serializers import (
    AuditLogSerializer,
    AuditLogFilterSerializer,
    AuditLogStatsSerializer,
)


class IsAdminOrSelf(permissions.BasePermission):
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if request.user.is_admin:
            return True
        return view.action in ['my_logs', 'stats']


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditLogSerializer
    permission_classes = [IsAdminOrSelf]

    def get_queryset(self):
        queryset = AuditLog.objects.select_related(
            'user', 'project', 'image'
        ).order_by('-created_at')
        
        if not self.request.user.is_admin:
            queryset = queryset.filter(user=self.request.user)
        
        user_id = self.request.query_params.get('user_id')
        if user_id and self.request.user.is_admin:
            try:
                queryset = queryset.filter(user_id=int(user_id))
            except (ValueError, TypeError):
                pass
        
        action = self.request.query_params.get('action')
        if action:
            queryset = queryset.filter(action=action)
        
        category = self.request.query_params.get('category')
        if category:
            queryset = queryset.filter(category=category)
        
        project_id = self.request.query_params.get('project_id')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        image_id = self.request.query_params.get('image_id')
        if image_id:
            queryset = queryset.filter(image_id=image_id)
        
        success = self.request.query_params.get('success')
        if success is not None:
            queryset = queryset.filter(success=success.lower() == 'true')
        
        start_date = self.request.query_params.get('start_date')
        if start_date:
            try:
                start_dt = datetime.fromisoformat(start_date)
                queryset = queryset.filter(created_at__gte=start_dt)
            except (ValueError, TypeError):
                pass
        
        end_date = self.request.query_params.get('end_date')
        if end_date:
            try:
                end_dt = datetime.fromisoformat(end_date)
                queryset = queryset.filter(created_at__lte=end_dt)
            except (ValueError, TypeError):
                pass
        
        ip_address = self.request.query_params.get('ip_address')
        if ip_address:
            queryset = queryset.filter(ip_address=ip_address)
        
        return queryset

    @action(detail=False, methods=['get'])
    def my_logs(self, request):
        queryset = self.get_queryset().filter(user=request.user)
        
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def stats(self, request):
        queryset = self.get_queryset()
        
        total_count = queryset.count()
        success_count = queryset.filter(success=True).count()
        failure_count = total_count - success_count
        
        by_category = {}
        for cat in queryset.values('category').annotate(count=Count('id')).order_by('-count'):
            by_category[cat['category']] = {
                'label': dict(AuditLogCategory.choices).get(cat['category'], cat['category']),
                'count': cat['count']
            }
        
        by_action = {}
        for act in queryset.values('action').annotate(count=Count('id')).order_by('-count')[:20]:
            by_action[act['action']] = {
                'label': dict(AuditLogAction.choices).get(act['action'], act['action']),
                'count': act['count']
            }
        
        by_user = []
        if request.user.is_admin:
            for user_data in queryset.values(
                'user__id', 'user__email', 'user__first_name', 'user__last_name'
            ).annotate(count=Count('id')).order_by('-count')[:20]:
                if user_data['user__id']:
                    by_user.append({
                        'user_id': user_data['user__id'],
                        'email': user_data['user__email'],
                        'full_name': f"{user_data['user__first_name'] or ''} {user_data['user__last_name'] or ''}".strip(),
                        'count': user_data['count']
                    })
        
        recent_activities = []
        recent_logs = queryset[:10]
        for log in recent_logs:
            recent_activities.append({
                'id': str(log.id),
                'action': log.action,
                'action_display': log.get_action_display(),
                'category': log.category,
                'description': log.description,
                'success': log.success,
                'created_at': log.created_at.isoformat(),
            })
        
        stats = {
            'total_count': total_count,
            'success_count': success_count,
            'failure_count': failure_count,
            'success_rate': round((success_count / total_count * 100), 2) if total_count > 0 else 0,
            'by_category': by_category,
            'by_action': by_action,
            'by_user': by_user,
            'recent_activities': recent_activities,
        }
        
        return Response(stats)

    @action(detail=False, methods=['get'])
    def dashboard(self, request):
        queryset = self.get_queryset()
        
        now = timezone.now()
        last_24h = now - timedelta(hours=24)
        last_7d = now - timedelta(days=7)
        last_30d = now - timedelta(days=30)
        
        activity_by_hour = []
        for i in range(24):
            hour_start = now - timedelta(hours=i+1)
            hour_end = now - timedelta(hours=i)
            count = queryset.filter(created_at__gte=hour_start, created_at__lt=hour_end).count()
            activity_by_hour.append({
                'hour': i,
                'count': count,
                'time': hour_start.strftime('%H:00')
            })
        
        activity_by_hour.reverse()
        
        activity_by_day = []
        for i in range(7):
            day_start = now - timedelta(days=i+1)
            day_end = now - timedelta(days=i)
            count = queryset.filter(created_at__gte=day_start, created_at__lt=day_end).count()
            activity_by_day.append({
                'day': i,
                'count': count,
                'date': day_start.strftime('%Y-%m-%d')
            })
        
        activity_by_day.reverse()
        
        dashboard = {
            'last_24h_count': queryset.filter(created_at__gte=last_24h).count(),
            'last_7d_count': queryset.filter(created_at__gte=last_7d).count(),
            'last_30d_count': queryset.filter(created_at__gte=last_30d).count(),
            'activity_by_hour': activity_by_hour,
            'activity_by_day': activity_by_day,
        }
        
        return Response(dashboard)

    @action(detail=False, methods=['get'])
    def export_csv(self, request):
        if not request.user.is_admin:
            return Response(
                {'error': '无权限导出审计日志'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        queryset = self.get_queryset()
        
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="audit_logs_{timezone.now().strftime("%Y%m%d_%H%M%S")}.csv"'
        
        writer = csv.writer(response)
        writer.writerow([
            'ID', '操作时间', '用户ID', '用户邮箱', '用户姓名',
            '操作类型', '操作分类', '描述',
            '关联项目', '关联影像', '关联标注',
            'IP地址', '请求方法', 'API端点',
            '是否成功', '错误信息', '详细信息'
        ])
        
        for log in queryset.iterator():
            writer.writerow([
                str(log.id),
                log.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                log.user_id if log.user else '',
                log.user.email if log.user else '',
                log.user.get_full_name() if log.user else '',
                log.get_action_display(),
                log.get_category_display(),
                log.description,
                log.project.name if log.project else '',
                log.image.name if log.image else '',
                str(log.annotation_id) if log.annotation_id else '',
                log.ip_address or '',
                log.request_method or '',
                log.endpoint or '',
                '是' if log.success else '否',
                log.error_message or '',
                json.dumps(log.details, ensure_ascii=False) if log.details else '',
            ])
        
        return response

    @action(detail=False, methods=['get'])
    def export_json(self, request):
        if not request.user.is_admin:
            return Response(
                {'error': '无权限导出审计日志'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        queryset = self.get_queryset()
        
        serializer = self.get_serializer(queryset, many=True)
        
        response = HttpResponse(
            content=json.dumps({'logs': serializer.data}, ensure_ascii=False, indent=2),
            content_type='application/json'
        )
        response['Content-Disposition'] = f'attachment; filename="audit_logs_{timezone.now().strftime("%Y%m%d_%H%M%S")}.json"'
        
        return response

    @action(detail=False, methods=['get'])
    def action_types(self, request):
        actions = []
        for value, label in AuditLogAction.choices:
            actions.append({
                'value': value,
                'label': label,
                'category': AuditLogCategory.AUTHENTICATION if 'login' in value.lower() else AuditLogCategory.SYSTEM
            })
        return Response(actions)

    @action(detail=False, methods=['get'])
    def categories(self, request):
        categories = []
        for value, label in AuditLogCategory.choices:
            categories.append({
                'value': value,
                'label': label,
            })
        return Response(categories)
