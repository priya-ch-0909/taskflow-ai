from django.contrib import admin
from .models import ActivityLog, Project, Task, TaskAttachment, TaskComment, User

admin.site.register(User)
admin.site.register(Project)
admin.site.register(Task)
admin.site.register(TaskAttachment)
admin.site.register(TaskComment)
admin.site.register(ActivityLog)
