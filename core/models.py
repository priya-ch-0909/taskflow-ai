from io import BytesIO
from PIL import Image
from django.contrib.auth.models import AbstractUser
from django.core.files.base import ContentFile
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    ROLE_ADMIN = 'admin'
    ROLE_MANAGER = 'manager'
    ROLE_MEMBER = 'member'

    ROLE_CHOICES = [
        (ROLE_ADMIN, 'Admin'),
        (ROLE_MANAGER, 'Project Manager'),
        (ROLE_MEMBER, 'Team Member'),
    ]

    ROLE_DEFAULT_COLORS = {
        ROLE_ADMIN: '#6366f1',     # Indigo
        ROLE_MANAGER: '#0ea5e9',   # Sky Blue
        ROLE_MEMBER: '#10b981',    # Emerald
    }

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_MEMBER)
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    accent_color = models.CharField(max_length=7, default='#10b981')
    job_title = models.CharField(max_length=80, blank=True, default='')

    @property
    def can_manage_projects(self):
        return self.role in (self.ROLE_ADMIN, self.ROLE_MANAGER) or self.is_superuser

    @property
    def is_admin_role(self):
        return self.role == self.ROLE_ADMIN or self.is_superuser

    @property
    def is_manager_role(self):
        return self.role == self.ROLE_MANAGER

    @property
    def is_member_role(self):
        return self.role == self.ROLE_MEMBER and not self.is_superuser

    @property
    def role_theme(self):
        """Return distinct UI theme tokens for each role."""
        themes = {
            self.ROLE_ADMIN: {
                'name': 'Admin Command',
                'badge_bg': 'rgba(99, 102, 241, 0.14)',
                'badge_text': '#4f46e5',
                'gradient': 'linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%)',
                'sidebar_bg': '#1e1b4b',
                'primary': self.accent_color or '#6366f1',
            },
            self.ROLE_MANAGER: {
                'name': 'Manager Studio',
                'badge_bg': 'rgba(14, 165, 233, 0.14)',
                'badge_text': '#0284c7',
                'gradient': 'linear-gradient(135deg, #0284c7 0%, #06b6d4 100%)',
                'sidebar_bg': '#0c243b',
                'primary': self.accent_color or '#0ea5e9',
            },
            self.ROLE_MEMBER: {
                'name': 'Member Workspace',
                'badge_bg': 'rgba(16, 185, 129, 0.14)',
                'badge_text': '#059669',
                'gradient': 'linear-gradient(135deg, #059669 0%, #14b8a6 100%)',
                'sidebar_bg': '#0f2922',
                'primary': self.accent_color or '#10b981',
            },
        }
        key = self.ROLE_ADMIN if self.is_admin_role else self.role
        return themes.get(key, themes[self.ROLE_MEMBER])

    @property
    def initials(self):
        full = (self.get_full_name() or self.username).strip()
        parts = full.split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[1][0]).upper()
        return full[:2].upper()

    def save(self, *args, **kwargs):
        if not self.accent_color:
            self.accent_color = self.ROLE_DEFAULT_COLORS.get(self.role, '#10b981')
        # Resize uploaded avatar using Pillow to keep storage lightweight
        if self.avatar and hasattr(self.avatar, 'file') and not self._state.adding:
            try:
                img = Image.open(self.avatar)
                if img.height > 256 or img.width > 256:
                    img = img.convert('RGB')
                    img.thumbnail((256, 256))
                    buffer = BytesIO()
                    img.save(buffer, format='JPEG', quality=85)
                    self.avatar.save(
                        f"{self.username}_avatar.jpg",
                        ContentFile(buffer.getvalue()),
                        save=False,
                    )
            except Exception:
                pass
        super().save(*args, **kwargs)


class Project(models.Model):
    name = models.CharField(max_length=140)
    description = models.TextField(blank=True)
    color = models.CharField(max_length=7, default='#6366f1')
    deadline = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='created_projects')
    members = models.ManyToManyField(User, related_name='projects', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    @property
    def progress_percent(self):
        total = self.tasks.count()
        if total == 0:
            return 0
        done = self.tasks.filter(status=Task.STATUS_DONE).count()
        return round((done / total) * 100)


class Task(models.Model):
    STATUS_TODO = 'todo'
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_REVIEW = 'review'
    STATUS_DONE = 'done'

    STATUS_CHOICES = [
        (STATUS_TODO, 'To Do'),
        (STATUS_IN_PROGRESS, 'In Progress'),
        (STATUS_REVIEW, 'Review'),
        (STATUS_DONE, 'Done'),
    ]

    PRIORITY_LOW = 'low'
    PRIORITY_MEDIUM = 'medium'
    PRIORITY_HIGH = 'high'
    PRIORITY_URGENT = 'urgent'

    PRIORITY_CHOICES = [
        (PRIORITY_LOW, 'Low'),
        (PRIORITY_MEDIUM, 'Medium'),
        (PRIORITY_HIGH, 'High'),
        (PRIORITY_URGENT, 'Urgent'),
    ]

    CATEGORY_CHOICES = [
        ('Frontend', 'Frontend'),
        ('Backend', 'Backend'),
        ('Database', 'Database'),
        ('UI/UX', 'UI/UX'),
        ('Testing', 'Testing'),
        ('DevOps', 'DevOps'),
        ('Documentation', 'Documentation'),
        ('General', 'General'),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='tasks')
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_TODO)
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default=PRIORITY_MEDIUM)
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default='General')
    estimated_hours = models.DecimalField(max_digits=5, decimal_places=1, default=2.0)
    due_date = models.DateField(null=True, blank=True)
    assigned_to = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_tasks'
    )
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='created_tasks')
    position = models.PositiveIntegerField(default=0)
    ai_suggested = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['position', '-updated_at']

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"

    @property
    def is_overdue(self):
        if self.due_date and self.status != self.STATUS_DONE:
            return self.due_date < timezone.localdate()
        return False

    def save(self, *args, **kwargs):
        if self.status == self.STATUS_DONE and self.completed_at is None:
            self.completed_at = timezone.now()
        elif self.status != self.STATUS_DONE:
            self.completed_at = None
        super().save(*args, **kwargs)


class TaskAttachment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='attachments')
    uploaded_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='uploads')
    file = models.FileField(upload_to='submissions/', blank=True, null=True)
    note = models.TextField(blank=True)
    is_submission = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def filename(self):
        if self.file:
            return self.file.name.split('/')[-1]
        return ''


class TaskComment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name='comments')
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


class ActivityLog(models.Model):
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='activities')
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True, related_name='activities')
    task = models.ForeignKey(Task, on_delete=models.CASCADE, null=True, blank=True, related_name='activities')
    action = models.CharField(max_length=255)
    detail = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
