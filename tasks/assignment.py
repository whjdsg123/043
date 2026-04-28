import random
from collections import defaultdict
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from .models import (
    Task,
    TaskStatus,
    TaskType,
    AssignmentStrategy,
    TaskAssignmentHistory,
    TaskStatusHistory,
    UserWorkload,
)
from projects.models import ProjectMember, ProjectRole
from users.models import UserRole


class TaskAssignmentService:
    def __init__(self, project):
        self.project = project

    def get_available_annotators(self):
        return ProjectMember.objects.filter(
            project=self.project,
            role=ProjectRole.ANNOTATOR,
            user__is_active=True
        ).select_related('user').prefetch_related('user__workload')

    def get_available_reviewers(self):
        return ProjectMember.objects.filter(
            project=self.project,
            role=ProjectRole.REVIEWER,
            user__is_active=True
        ).select_related('user').prefetch_related('user__workload')

    def assign_round_robin(self, tasks, task_type=TaskType.ANNOTATION):
        if task_type == TaskType.ANNOTATION:
            members = list(self.get_available_annotators())
        else:
            members = list(self.get_available_reviewers())
        
        if not members:
            return [], '没有可用的{}'.format(
                '标注员' if task_type == TaskType.ANNOTATION else '审核员'
            )
        
        assigned_count = defaultdict(int)
        results = []
        
        for i, task in enumerate(tasks):
            member = members[i % len(members)]
            self._assign_task(task, member.user, AssignmentStrategy.ROUND_ROBIN)
            assigned_count[member.user.id] += 1
            results.append({
                'task_id': str(task.id),
                'user_id': member.user.id,
                'user_name': member.user.get_full_name(),
            })
        
        return results, None

    def assign_load_balance(self, tasks, task_type=TaskType.ANNOTATION):
        if task_type == TaskType.ANNOTATION:
            members = list(self.get_available_annotators())
        else:
            members = list(self.get_available_reviewers())
        
        if not members:
            return [], '没有可用的{}'.format(
                '标注员' if task_type == TaskType.ANNOTATION else '审核员'
            )
        
        results = []
        
        for task in tasks:
            best_member = min(
                members,
                key=lambda m: self._get_user_current_load(m.user, task_type)
            )
            
            self._assign_task(task, best_member.user, AssignmentStrategy.LOAD_BALANCE)
            results.append({
                'task_id': str(task.id),
                'user_id': best_member.user.id,
                'user_name': best_member.user.get_full_name(),
            })
        
        return results, None

    def assign_skill_based(self, tasks, task_type=TaskType.ANNOTATION):
        if task_type == TaskType.ANNOTATION:
            members = list(self.get_available_annotators())
        else:
            members = list(self.get_available_reviewers())
        
        if not members:
            return [], '没有可用的{}'.format(
                '标注员' if task_type == TaskType.ANNOTATION else '审核员'
            )
        
        sorted_members = sorted(
            members,
            key=lambda m: (
                -getattr(m.user.workload, 'accuracy_rate', 0) if hasattr(m.user, 'workload') else 0,
                getattr(m.user.workload, 'efficiency_score', 0) if hasattr(m.user, 'workload') else 0,
            ),
            reverse=True
        )
        
        results = []
        
        for task in tasks:
            best_member = min(
                sorted_members,
                key=lambda m: self._get_user_current_load(m.user, task_type)
            )
            
            self._assign_task(task, best_member.user, AssignmentStrategy.SKILL_BASED)
            results.append({
                'task_id': str(task.id),
                'user_id': best_member.user.id,
                'user_name': best_member.user.get_full_name(),
            })
        
        return results, None

    def assign_manual(self, task, user, reason=''):
        return self._assign_task(task, user, AssignmentStrategy.MANUAL, reason)

    def reassign_task(self, task, new_user, reason=''):
        old_user = task.assignee
        
        self._assign_task(task, new_user, AssignmentStrategy.MANUAL, reason, old_user)
        
        return old_user

    def _get_user_current_load(self, user, task_type):
        current_load = Task.objects.filter(
            assignee=user,
            project=self.project,
            type=task_type,
            status__in=[TaskStatus.ASSIGNED, TaskStatus.IN_PROGRESS, TaskStatus.PAUSED]
        ).count()
        
        if hasattr(user, 'workload'):
            current_load += user.workload.current_in_progress
        
        return current_load

    @transaction.atomic
    def _assign_task(self, task, user, strategy, reason='', old_user=None):
        TaskAssignmentHistory.objects.create(
            task=task,
            from_user=old_user,
            to_user=user,
            assigned_by=self._get_current_user() if hasattr(self, '_current_user') else None,
            reason=reason,
            strategy=strategy,
        )
        
        if old_user:
            TaskStatusHistory.objects.create(
                task=task,
                from_status=task.status,
                to_status=TaskStatus.ASSIGNED,
                changed_by=self._get_current_user() if hasattr(self, '_current_user') else None,
                comment=f'任务从 {old_user.get_full_name()} 重新分配给 {user.get_full_name()}',
            )
        else:
            TaskStatusHistory.objects.create(
                task=task,
                from_status=task.status,
                to_status=TaskStatus.ASSIGNED,
                changed_by=self._get_current_user() if hasattr(self, '_current_user') else None,
                comment=f'任务分配给 {user.get_full_name()}',
            )
        
        task.assignee = user
        task.status = TaskStatus.ASSIGNED
        task.assignment_strategy = strategy
        task.save()
        
        self._update_user_workload(user)
        
        return task

    def _get_current_user(self):
        if hasattr(self, '_current_user'):
            return self._current_user
        return None

    def set_current_user(self, user):
        self._current_user = user

    def _update_user_workload(self, user):
        workload, created = UserWorkload.objects.get_or_create(user=user)
        
        pending_tasks = Task.objects.filter(
            assignee=user,
            status=TaskStatus.ASSIGNED
        )
        in_progress_tasks = Task.objects.filter(
            assignee=user,
            status=TaskStatus.IN_PROGRESS
        )
        
        workload.current_pending = pending_tasks.count()
        workload.current_in_progress = in_progress_tasks.count()
        workload.save()

    @transaction.atomic
    def auto_assign_pending_tasks(self, strategy=AssignmentStrategy.LOAD_BALANCE):
        pending_tasks = list(Task.objects.filter(
            project=self.project,
            status=TaskStatus.PENDING,
            assignee__isnull=True
        ))
        
        if not pending_tasks:
            return [], '没有待分配的任务'
        
        annotation_tasks = [t for t in pending_tasks if t.type == TaskType.ANNOTATION]
        review_tasks = [t for t in pending_tasks if t.type == TaskType.REVIEW]
        
        results = []
        
        if annotation_tasks:
            if strategy == AssignmentStrategy.ROUND_ROBIN:
                ann_results, ann_error = self.assign_round_robin(annotation_tasks, TaskType.ANNOTATION)
            elif strategy == AssignmentStrategy.SKILL_BASED:
                ann_results, ann_error = self.assign_skill_based(annotation_tasks, TaskType.ANNOTATION)
            else:
                ann_results, ann_error = self.assign_load_balance(annotation_tasks, TaskType.ANNOTATION)
            
            if ann_results:
                results.extend(ann_results)
        
        if review_tasks:
            if strategy == AssignmentStrategy.ROUND_ROBIN:
                rev_results, rev_error = self.assign_round_robin(review_tasks, TaskType.REVIEW)
            elif strategy == AssignmentStrategy.SKILL_BASED:
                rev_results, rev_error = self.assign_skill_based(review_tasks, TaskType.REVIEW)
            else:
                rev_results, rev_error = self.assign_load_balance(review_tasks, TaskType.REVIEW)
            
            if rev_results:
                results.extend(rev_results)
        
        return results, None


class ProgressTrackingService:
    def __init__(self, project):
        self.project = project

    def get_project_progress(self):
        total_tasks = Task.objects.filter(project=self.project).count()
        
        if total_tasks == 0:
            return {
                'total_tasks': 0,
                'completed_tasks': 0,
                'approved_tasks': 0,
                'in_progress_tasks': 0,
                'pending_tasks': 0,
                'overall_progress': 0.0,
            }
        
        completed_tasks = Task.objects.filter(
            project=self.project,
            status__in=[TaskStatus.COMPLETED, TaskStatus.APPROVED]
        ).count()
        
        approved_tasks = Task.objects.filter(
            project=self.project,
            status=TaskStatus.APPROVED
        ).count()
        
        in_progress_tasks = Task.objects.filter(
            project=self.project,
            status=TaskStatus.IN_PROGRESS
        ).count()
        
        pending_tasks = Task.objects.filter(
            project=self.project,
            status=TaskStatus.PENDING
        ).count()
        
        avg_progress = Task.objects.filter(project=self.project).aggregate(
            avg=models.Avg('progress')
        )['avg'] or 0.0
        
        return {
            'total_tasks': total_tasks,
            'completed_tasks': completed_tasks,
            'approved_tasks': approved_tasks,
            'in_progress_tasks': in_progress_tasks,
            'pending_tasks': pending_tasks,
            'overall_progress': round(avg_progress, 2),
            'completion_rate': round((completed_tasks / total_tasks * 100), 2),
            'approval_rate': round((approved_tasks / total_tasks * 100), 2) if total_tasks > 0 else 0,
        }

    def get_user_progress(self, user):
        total_assigned = Task.objects.filter(
            project=self.project,
            assignee=user
        ).count()
        
        if total_assigned == 0:
            return {
                'total_tasks': 0,
                'completed_tasks': 0,
                'approved_tasks': 0,
                'in_progress_tasks': 0,
                'by_type': {},
                'progress': 0.0,
            }
        
        completed_tasks = Task.objects.filter(
            project=self.project,
            assignee=user,
            status__in=[TaskStatus.COMPLETED, TaskStatus.APPROVED]
        ).count()
        
        approved_tasks = Task.objects.filter(
            project=self.project,
            assignee=user,
            status=TaskStatus.APPROVED
        ).count()
        
        in_progress_tasks = Task.objects.filter(
            project=self.project,
            assignee=user,
            status=TaskStatus.IN_PROGRESS
        ).count()
        
        by_type = {}
        for task_type in TaskType.values:
            count = Task.objects.filter(
                project=self.project,
                assignee=user,
                type=task_type
            ).count()
            completed = Task.objects.filter(
                project=self.project,
                assignee=user,
                type=task_type,
                status__in=[TaskStatus.COMPLETED, TaskStatus.APPROVED]
            ).count()
            by_type[task_type] = {
                'label': dict(TaskType.choices)[task_type],
                'total': count,
                'completed': completed,
                'progress': round((completed / count * 100), 2) if count > 0 else 0
            }
        
        avg_progress = Task.objects.filter(
            project=self.project,
            assignee=user
        ).aggregate(avg=models.Avg('progress'))['avg'] or 0.0
        
        return {
            'total_tasks': total_assigned,
            'completed_tasks': completed_tasks,
            'approved_tasks': approved_tasks,
            'in_progress_tasks': in_progress_tasks,
            'by_type': by_type,
            'progress': round(avg_progress, 2),
            'completion_rate': round((completed_tasks / total_assigned * 100), 2),
        }

    def get_task_progress_details(self, task):
        from annotations.models import Annotation, AnnotationStatus
        
        annotations = Annotation.objects.filter(
            image=task.image,
            annotator=task.assignee
        )
        
        status_counts = {}
        for status_val in AnnotationStatus.choices:
            status_counts[status_val[0]] = annotations.filter(status=status_val[0]).count()
        
        return {
            'task_id': str(task.id),
            'task_title': task.title,
            'task_status': task.status,
            'task_progress': task.progress,
            'annotation_count': task.annotation_count,
            'min_required': task.min_annotations,
            'max_allowed': task.max_annotations,
            'annotations_by_status': status_counts,
            'started_at': task.started_at,
            'estimated_duration': task.estimated_duration,
            'due_date': task.due_date,
        }
