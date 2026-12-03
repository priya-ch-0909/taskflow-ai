from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('register/', views.register_view, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('profile/', views.profile_view, name='profile'),

    path('kanban/', views.kanban_view, name='kanban'),
    path('kanban/<int:project_id>/', views.kanban_view, name='kanban_project'),
    path('api/tasks/move/', views.api_move_task, name='api_move_task'),
    path('api/ai/analyze/', views.api_ai_analyze, name='api_ai_analyze'),
    path('api/analytics/', views.api_analytics, name='api_analytics'),

    path('projects/', views.project_list_view, name='project_list'),
    path('projects/new/', views.project_create_view, name='project_create'),
    path('projects/<int:pk>/', views.project_detail_view, name='project_detail'),

    path('tasks/new/', views.task_create_view, name='task_create'),
    path('tasks/<int:pk>/', views.task_detail_view, name='task_detail'),

    path('analytics/', views.analytics_view, name='analytics'),
    path('activity/', views.activity_feed_view, name='activity_feed'),
    path('team/', views.team_view, name='team'),
]
