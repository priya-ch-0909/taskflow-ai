import json
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .ai_engine import analyze_task_input, generate_standup_and_advice
from .forms import (
    CustomLoginForm,
    CustomRegisterForm,
    ProfileUpdateForm,
    ProjectForm,
    TaskAttachmentForm,
    TaskCommentForm,
    TaskForm,
)
from .models import ActivityLog, Project, Task, User


def _scoped_projects(user):
    if user.is_admin_role:
        return Project.objects.all()
    return Project.objects.filter(Q(created_by=user) | Q(members=user)).distinct()


def _scoped_tasks(user):
    if user.is_admin_role:
        return Task.objects.select_related('project', 'assigned_to', 'created_by')
    projects = _scoped_projects(user)
    if user.is_manager_role:
        return Task.objects.filter(project__in=projects).select_related('project', 'assigned_to', 'created_by')
    return Task.objects.filter(
        Q(assigned_to=user) | Q(project__in=projects)
    ).distinct().select_related('project', 'assigned_to', 'created_by')


def _log_activity(actor, action, detail='', project=None, task=None):
    ActivityLog.objects.create(
        actor=actor,
        project=project,
        task=task,
        action=action,
        detail=detail,
    )


def register_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    form = CustomRegisterForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, f'Welcome, {user.first_name or user.username}! Your {user.get_role_display()} workspace is ready.')
        return redirect('dashboard')
    return render(request, 'core/auth/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    form = CustomLoginForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        login(request, user)
        return redirect('dashboard')
    return render(request, 'core/auth/login.html', {'form': form})


@login_required
def logout_view(request):
    logout(request)
    return redirect('login')


@login_required
def dashboard_view(request):
    user = request.user
    projects = _scoped_projects(user)
    tasks = _scoped_tasks(user)

    my_tasks = tasks.filter(assigned_to=user) if user.is_member_role else tasks
    total_tasks = my_tasks.count()
    done_tasks = my_tasks.filter(status=Task.STATUS_DONE).count()
    in_progress_tasks = my_tasks.filter(status__in=[Task.STATUS_IN_PROGRESS, Task.STATUS_REVIEW]).count()
    overdue_tasks = my_tasks.filter(due_date__lt=timezone.localdate()).exclude(status=Task.STATUS_DONE).count()

    team_users = User.objects.all() if user.can_manage_projects else None
    ai_insights = generate_standup_and_advice(user, tasks, team_users=team_users)

    activities = ActivityLog.objects.filter(
        Q(project__in=projects) | Q(actor=user)
    ).distinct().select_related('actor', 'project', 'task')[:12]

    context = {
        'projects': projects[:6],
        'total_projects': projects.count(),
        'total_tasks': total_tasks,
        'done_tasks': done_tasks,
        'in_progress_tasks': in_progress_tasks,
        'overdue_tasks': overdue_tasks,
        'recent_tasks': my_tasks.order_by('-updated_at')[:8],
        'ai_insights': ai_insights,
        'activities': activities,
    }
    return render(request, 'core/dashboard.html', context)


@login_required
def kanban_view(request, project_id=None):
    user = request.user
    projects = _scoped_projects(user)
    selected_project = None
    tasks = _scoped_tasks(user)

    if project_id:
        selected_project = get_object_or_404(projects, pk=project_id)
        tasks = tasks.filter(project=selected_project)

    columns = [
        {'key': Task.STATUS_TODO, 'label': 'To Do', 'icon': 'fa-circle-dot', 'color': '#64748b', 'tasks': []},
        {'key': Task.STATUS_IN_PROGRESS, 'label': 'In Progress', 'icon': 'fa-spinner', 'color': '#0ea5e9', 'tasks': []},
        {'key': Task.STATUS_REVIEW, 'label': 'Review', 'icon': 'fa-magnifying-glass', 'color': '#f59e0b', 'tasks': []},
        {'key': Task.STATUS_DONE, 'label': 'Done', 'icon': 'fa-circle-check', 'color': '#10b981', 'tasks': []},
    ]
    col_map = {c['key']: c for c in columns}
    for task in tasks.order_by('position', '-updated_at'):
        col_map[task.status]['tasks'].append(task)

    return render(request, 'core/kanban.html', {
        'columns': columns,
        'projects': projects,
        'selected_project': selected_project,
    })


@login_required
@require_POST
def api_move_task(request):
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except json.JSONDecodeError:
        return JsonResponse({'ok': False, 'error': 'Invalid JSON payload.'}, status=400)

    task_id = payload.get('task_id')
    new_status = payload.get('status')
    ordered_ids = payload.get('ordered_ids', [])

    valid_statuses = {c[0] for c in Task.STATUS_CHOICES}
    if new_status not in valid_statuses:
        return JsonResponse({'ok': False, 'error': 'Invalid status.'}, status=400)

    task = get_object_or_404(_scoped_tasks(request.user), pk=task_id)

    # Members can only move tasks assigned to them
    if request.user.is_member_role and task.assigned_to_id != request.user.id:
        return JsonResponse(
            {'ok': False, 'error': 'Team Members can only move tasks assigned to them.'},
            status=403,
        )

    old_status_display = task.get_status_display()
    task.status = new_status
    task.save()

    # Persist column order
    for idx, tid in enumerate(ordered_ids):
        Task.objects.filter(pk=tid).update(position=idx)

    if old_status_display != task.get_status_display():
        _log_activity(
            actor=request.user,
            action=f'moved "{task.title}"',
            detail=f'{old_status_display} → {task.get_status_display()}',
            project=task.project,
            task=task,
        )

    return JsonResponse({'ok': True, 'status': task.status, 'status_label': task.get_status_display()})


@login_required
def project_list_view(request):
    projects = _scoped_projects(request.user).annotate(task_count=Count('tasks'))
    return render(request, 'core/project_list.html', {'projects': projects})


@login_required
def project_create_view(request):
    if not request.user.can_manage_projects:
        messages.error(request, 'Only Admins and Project Managers can create projects.')
        return redirect('project_list')

    form = ProjectForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        project = form.save(commit=False)
        project.created_by = request.user
        project.save()
        form.save_m2m()
        project.members.add(request.user)
        _log_activity(request.user, f'created project "{project.name}"', project=project)
        messages.success(request, f'Project "{project.name}" created!')
        return redirect('project_detail', pk=project.pk)
    return render(request, 'core/project_form.html', {'form': form, 'title': 'Create Project'})


@login_required
def project_detail_view(request, pk):
    project = get_object_or_404(_scoped_projects(request.user), pk=pk)
    tasks = project.tasks.select_related('assigned_to', 'created_by')
    activities = project.activities.select_related('actor', 'task')[:15]
    return render(request, 'core/project_detail.html', {
        'project': project,
        'tasks': tasks,
        'activities': activities,
    })


@login_required
def task_create_view(request):
    if not request.user.can_manage_projects:
        messages.error(request, 'Only Admins and Project Managers can create and assign tasks.')
        return redirect('kanban')

    initial = {}
    if request.GET.get('project'):
        initial['project'] = request.GET.get('project')

    form = TaskForm(request.POST or None, user=request.user, initial=initial)
    if request.method == 'POST' and form.is_valid():
        task = form.save(commit=False)
        task.created_by = request.user
        task.due_date = form.cleaned_data.get('natural_due_date')
        task.ai_suggested = request.POST.get('ai_applied') == '1'
        task.save()
        if task.assigned_to:
            task.project.members.add(task.assigned_to)
        _log_activity(
            request.user,
            f'created task "{task.title}"',
            detail=f'Assigned to {task.assigned_to.username}' if task.assigned_to else 'Unassigned',
            project=task.project,
            task=task,
        )
        messages.success(request, f'Task "{task.title}" created!')
        return redirect('kanban_project', project_id=task.project_id)
    return render(request, 'core/task_form.html', {'form': form, 'title': 'Create Task'})


@login_required
def task_detail_view(request, pk):
    task = get_object_or_404(_scoped_tasks(request.user), pk=pk)
    attachment_form = TaskAttachmentForm()
    comment_form = TaskCommentForm()

    if request.method == 'POST':
        action_type = request.POST.get('action_type')
        if action_type == 'attachment':
            attachment_form = TaskAttachmentForm(request.POST, request.FILES)
            if attachment_form.is_valid():
                att = attachment_form.save(commit=False)
                att.task = task
                att.uploaded_by = request.user
                att.save()
                _log_activity(
                    request.user,
                    f'submitted work on "{task.title}"',
                    detail=att.note[:120] if att.note else att.filename,
                    project=task.project,
                    task=task,
                )
                messages.success(request, 'Work submission uploaded!')
                return redirect('task_detail', pk=task.pk)
        elif action_type == 'comment':
            comment_form = TaskCommentForm(request.POST)
            if comment_form.is_valid():
                comment = comment_form.save(commit=False)
                comment.task = task
                comment.author = request.user
                comment.save()
                _log_activity(
                    request.user,
                    f'commented on "{task.title}"',
                    detail=comment.body[:120],
                    project=task.project,
                    task=task,
                )
                messages.success(request, 'Comment posted!')
                return redirect('task_detail', pk=task.pk)

    return render(request, 'core/task_detail.html', {
        'task': task,
        'attachment_form': attachment_form,
        'comment_form': comment_form,
        'attachments': task.attachments.select_related('uploaded_by'),
        'comments': task.comments.select_related('author'),
        'activities': task.activities.select_related('actor')[:15],
    })


@login_required
@require_POST
def api_ai_analyze(request):
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except json.JSONDecodeError:
        return JsonResponse({'ok': False, 'error': 'Invalid JSON'}, status=400)

    title = payload.get('title', '')
    description = payload.get('description', '')
    due_phrase = payload.get('due_phrase', '')
    result = analyze_task_input(title, description, due_phrase)
    return JsonResponse({'ok': True, **result})


@login_required
def api_analytics(request):
    tasks = _scoped_tasks(request.user)
    today = timezone.localdate()

    # 1. Completion trend (last 7 days)
    trend_labels = []
    trend_values = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        trend_labels.append(d.strftime('%b %d'))
        trend_values.append(tasks.filter(status=Task.STATUS_DONE, completed_at__date=d).count())

    # 2. Status doughnut
    status_counts = [
        tasks.filter(status=Task.STATUS_TODO).count(),
        tasks.filter(status=Task.STATUS_IN_PROGRESS).count(),
        tasks.filter(status=Task.STATUS_REVIEW).count(),
        tasks.filter(status=Task.STATUS_DONE).count(),
    ]

    # 3. Priority bar
    priority_counts = [
        tasks.filter(priority=Task.PRIORITY_LOW).count(),
        tasks.filter(priority=Task.PRIORITY_MEDIUM).count(),
        tasks.filter(priority=Task.PRIORITY_HIGH).count(),
        tasks.filter(priority=Task.PRIORITY_URGENT).count(),
    ]

    # 4. Team workload
    users = User.objects.annotate(
        active_count=Count('assigned_tasks', filter=~Q(assigned_tasks__status=Task.STATUS_DONE)),
        active_hours=Sum('assigned_tasks__estimated_hours', filter=~Q(assigned_tasks__status=Task.STATUS_DONE)),
    ).order_by('-active_count')[:8]

    workload_labels = [u.get_full_name() or u.username for u in users]
    workload_tasks = [u.active_count for u in users]
    workload_hours = [float(u.active_hours or 0) for u in users]

    return JsonResponse({
        'trend': {'labels': trend_labels, 'values': trend_values},
        'status': {'labels': ['To Do', 'In Progress', 'Review', 'Done'], 'values': status_counts},
        'priority': {'labels': ['Low', 'Medium', 'High', 'Urgent'], 'values': priority_counts},
        'workload': {'labels': workload_labels, 'tasks': workload_tasks, 'hours': workload_hours},
    })


@login_required
def analytics_view(request):
    return render(request, 'core/analytics.html')


@login_required
def activity_feed_view(request):
    projects = _scoped_projects(request.user)
    activities = ActivityLog.objects.filter(
        Q(project__in=projects) | Q(actor=request.user)
    ).distinct().select_related('actor', 'project', 'task')[:60]
    return render(request, 'core/activity_feed.html', {'activities': activities})


@login_required
def team_view(request):
    if request.method == 'POST' and request.user.is_admin_role:
        target_id = request.POST.get('user_id')
        new_role = request.POST.get('role')
        if new_role in dict(User.ROLE_CHOICES):
            target = get_object_or_404(User, pk=target_id)
            target.role = new_role
            target.accent_color = User.ROLE_DEFAULT_COLORS.get(new_role, target.accent_color)
            target.save()
            messages.success(request, f"Updated {target.username}'s role to {target.get_role_display()}.")
        return redirect('team')

    users = User.objects.annotate(
        active_tasks=Count('assigned_tasks', filter=~Q(assigned_tasks__status=Task.STATUS_DONE)),
        done_tasks=Count('assigned_tasks', filter=Q(assigned_tasks__status=Task.STATUS_DONE)),
    ).order_by('role', 'username')
    return render(request, 'core/team.html', {'team_users': users, 'role_choices': User.ROLE_CHOICES})


@login_required
def profile_view(request):
    form = ProfileUpdateForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Profile updated!')
        return redirect('profile')
    return render(request, 'core/profile.html', {'form': form})
