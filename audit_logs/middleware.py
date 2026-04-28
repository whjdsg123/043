import json
from django.utils.deprecation import MiddlewareMixin
from django.utils import timezone
from .models import log_action, AuditLogAction, AuditLogCategory


class AuditLogMiddleware(MiddlewareMixin):
    SKIP_PATHS = [
        '/api/token/',
        '/static/',
        '/media/',
        '/admin/jsi18n/',
    ]
    
    SKIP_METHODS = ['OPTIONS', 'HEAD']
    
    def should_log(self, request):
        if request.method in self.SKIP_METHODS:
            return False
        
        path = request.path
        for skip_path in self.SKIP_PATHS:
            if path.startswith(skip_path):
                return False
        
        if not request.user.is_authenticated:
            return False
        
        return True

    def process_response(self, request, response):
        if not self.should_log(request):
            return response
        
        path = request.path
        method = request.method
        
        action = self._determine_action(path, method)
        
        if action is None:
            return response
        
        details = {
            'path': path,
            'method': method,
            'status_code': response.status_code,
            'content_type': response.get('Content-Type', ''),
        }
        
        if hasattr(request, 'body') and request.body:
            try:
                body = json.loads(request.body)
                sensitive_fields = ['password', 'token', 'secret', 'api_key']
                for field in sensitive_fields:
                    if field in body:
                        body[field] = '***'
                details['request_body'] = body
            except (json.JSONDecodeError, UnicodeDecodeError):
                pass
        
        success = response.status_code < 400
        
        project_id = self._extract_project_id(path)
        image_id = self._extract_image_id(path)
        
        project = None
        image = None
        
        if project_id:
            from projects.models import Project
            try:
                project = Project.objects.get(pk=project_id)
            except Exception:
                pass
        
        if image_id:
            from images.models import Image
            try:
                image = Image.objects.get(pk=image_id)
            except Exception:
                pass
        
        log_action(
            action=action,
            user=request.user,
            description=f'{method} {path}',
            details=details,
            project=project,
            image=image,
            request=request,
            success=success,
            error_message='' if success else f'HTTP {response.status_code}',
        )
        
        return response

    def _determine_action(self, path, method):
        path_lower = path.lower()
        
        if '/api/projects/' in path_lower:
            if method == 'POST':
                if '/members/' in path_lower:
                    return AuditLogAction.PROJECT_MEMBER_ADD
                elif '/labels/' in path_lower:
                    return AuditLogAction.PROJECT_UPDATE
                else:
                    return AuditLogAction.PROJECT_CREATE
            elif method == 'PUT' or method == 'PATCH':
                if '/members/' in path_lower:
                    return AuditLogAction.PROJECT_MEMBER_UPDATE
                else:
                    return AuditLogAction.PROJECT_UPDATE
            elif method == 'DELETE':
                if '/members/' in path_lower:
                    return AuditLogAction.PROJECT_MEMBER_REMOVE
                else:
                    return AuditLogAction.PROJECT_DELETE
        
        if '/api/images/' in path_lower:
            if method == 'POST':
                if '/batch_upload/' in path_lower:
                    return AuditLogAction.IMAGE_BATCH_UPLOAD
                else:
                    return AuditLogAction.IMAGE_UPLOAD
            elif method == 'PUT' or method == 'PATCH':
                return AuditLogAction.IMAGE_UPDATE
            elif method == 'DELETE':
                return AuditLogAction.IMAGE_DELETE
            elif method == 'GET' and '/render/' not in path_lower:
                return AuditLogAction.VIEW_IMAGE
        
        if '/api/annotations/' in path_lower:
            if method == 'POST':
                if '/submit/' in path_lower:
                    return AuditLogAction.ANNOTATION_SUBMIT
                elif '/review/' in path_lower:
                    return AuditLogAction.REVIEW_CREATE
                else:
                    return AuditLogAction.ANNOTATION_CREATE
            elif method == 'PUT' or method == 'PATCH':
                return AuditLogAction.ANNOTATION_UPDATE
            elif method == 'DELETE':
                return AuditLogAction.ANNOTATION_DELETE
        
        if '/api/exports/' in path_lower:
            if '/coco/' in path_lower:
                return AuditLogAction.EXPORT_COCO
            elif '/yolo/' in path_lower:
                return AuditLogAction.EXPORT_YOLO
        
        if '/api/users/' in path_lower and method != 'GET':
            if '/activate/' in path_lower:
                return AuditLogAction.USER_ACTIVATE
            elif '/deactivate/' in path_lower:
                return AuditLogAction.USER_DEACTIVATE
            elif '/change-password/' in path_lower:
                return AuditLogAction.SETTINGS_UPDATE
            elif method == 'PUT' or method == 'PATCH':
                return AuditLogAction.USER_UPDATE
        
        return None

    def _extract_project_id(self, path):
        import re
        match = re.search(r'/projects/([0-9a-f-]{36})/', path)
        if match:
            return match.group(1)
        return None

    def _extract_image_id(self, path):
        import re
        match = re.search(r'/images/([0-9a-f-]{36})/', path)
        if match:
            return match.group(1)
        return None
