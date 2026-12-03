"""Pure-Python offline rule-based AI engine (no external APIs or keys required)."""

import re
from datetime import date, timedelta
from django.db.models import Count, Q, Sum
from django.utils import timezone


CATEGORY_KEYWORDS = {
    'Frontend': [
        'ui', 'html', 'css', 'bootstrap', 'react', 'vue', 'js', 'javascript',
        'frontend', 'navbar', 'sidebar', 'modal', 'responsive', 'chart', 'kanban',
        'drag', 'drop', 'sortable', 'layout', 'component', 'button', 'form', 'page',
    ],
    'Backend': [
        'api', 'view', 'endpoint', 'django', 'python', 'auth', 'login', 'logout',
        'permission', 'role', 'middleware', 'ajax', 'json', 'logic', 'service',
        'backend', 'server', 'route', 'url', 'session', 'email', 'export',
    ],
    'Database': [
        'sql', 'sqlite', 'mysql', 'postgres', 'postgresql', 'migration', 'model',
        'schema', 'query', 'index', 'foreign key', 'database', 'db', 'table', 'seed',
    ],
    'UI/UX': [
        'design', 'wireframe', 'figma', 'mockup', 'ux', 'theme', 'color', 'palette',
        'avatar', 'typography', 'accessibility', 'icon', 'animation', 'prototype',
    ],
    'Testing': [
        'test', 'unit test', 'pytest', 'qa', 'bug', 'fix', 'debug', 'verify',
        'validation', 'edge case', 'regression', 'coverage', 'lint',
    ],
    'DevOps': [
        'deploy', 'docker', 'ci', 'cd', 'pipeline', 'nginx', 'gunicorn', 'ssl',
        'server', 'env', 'backup', 'monitor', 'performance', 'cache',
    ],
    'Documentation': [
        'doc', 'docs', 'readme', 'documentation', 'guide', 'manual', 'report',
        'presentation', 'slides', 'diagram', 'changelog', 'wiki',
    ],
}

URGENT_WORDS = {'urgent', 'asap', 'immediately', 'critical', 'blocker', 'crash', 'down', 'security', 'hotfix', 'emergency'}
HIGH_WORDS = {'important', 'priority', 'deadline', 'broken', 'error', 'bug', 'fail', 'failing', 'must', 'required'}
LOW_WORDS = {'minor', 'typo', 'cleanup', 'optional', 'later', 'nice to have', 'polish', 'cosmetic'}

COMPLEX_WORDS = {'architecture', 'integration', 'migration', 'authentication', 'dashboard', 'analytics', 'refactor', 'kanban', 'engine', 'pipeline'}
MEDIUM_WORDS = {'crud', 'form', 'endpoint', 'modal', 'upload', 'filter', 'search', 'chart', 'report', 'permission'}
SIMPLE_WORDS = {'typo', 'text', 'label', 'color', 'icon', 'rename', 'tweak', 'comment', 'link'}

WEEKDAYS = {
    'monday': 0, 'mon': 0,
    'tuesday': 1, 'tue': 1, 'tues': 1,
    'wednesday': 2, 'wed': 2,
    'thursday': 3, 'thu': 3, 'thur': 3, 'thurs': 3,
    'friday': 4, 'fri': 4,
    'saturday': 5, 'sat': 5,
    'sunday': 6, 'sun': 6,
}


def parse_natural_date(text: str, reference_date: date | None = None):
    """Parse natural-language date expressions from text."""
    if not text:
        return None, None

    ref = reference_date or timezone.localdate()
    lower = text.lower()

    if 'day after tomorrow' in lower:
        return ref + timedelta(days=2), 'day after tomorrow'
    if 'tomorrow' in lower:
        return ref + timedelta(days=1), 'tomorrow'
    if 'today' in lower or 'tonight' in lower:
        return ref, 'today'
    if 'end of week' in lower or re.search(r'\beow\b', lower):
        days_until_friday = (4 - ref.weekday()) % 7
        return ref + timedelta(days=days_until_friday), 'end of week'
    if 'next week' in lower:
        return ref + timedelta(days=7), 'next week'
    if 'next month' in lower:
        return ref + timedelta(days=30), 'next month'

    # "in N days" / "in N weeks"
    m_days = re.search(r'\bin\s+(\d+)\s+days?\b', lower)
    if m_days:
        n = int(m_days.group(1))
        return ref + timedelta(days=n), m_days.group(0)

    m_weeks = re.search(r'\bin\s+(\d+)\s+weeks?\b', lower)
    if m_weeks:
        n = int(m_weeks.group(1))
        return ref + timedelta(weeks=n), m_weeks.group(0)

    # "next <weekday>" or "this <weekday>" or "by <weekday>"
    m_wd = re.search(
        r'\b(next|this|on|by)?\s*(monday|mon|tuesday|tues|tue|wednesday|wed|thursday|thurs|thur|thu|friday|fri|saturday|sat|sunday|sun)\b',
        lower,
    )
    if m_wd:
        modifier = m_wd.group(1) or ''
        target_wd = WEEKDAYS[m_wd.group(2)]
        days_ahead = (target_wd - ref.weekday()) % 7
        if modifier == 'next' or days_ahead == 0:
            days_ahead = days_ahead + 7 if days_ahead == 0 else days_ahead
            if modifier == 'next' and days_ahead < 7:
                days_ahead += 7
        return ref + timedelta(days=days_ahead), m_wd.group(0).strip()

    # Explicit ISO date YYYY-MM-DD
    m_iso = re.search(r'\b(\d{4})-(\d{2})-(\d{2})\b', lower)
    if m_iso:
        try:
            d = date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
            return d, m_iso.group(0)
        except ValueError:
            pass

    return None, None


def detect_category(title: str, description: str = '') -> str:
    """Detect the best matching task category via keyword scoring."""
    combined = f"{title} {description}".lower()
    scores = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = sum(1 for kw in keywords if re.search(rf'\b{re.escape(kw)}\b', combined))
        if score > 0:
            scores[category] = score

    if not scores:
        return 'General'
    return max(scores, key=scores.get)


def suggest_priority(title: str, description: str = '', due_date: date | None = None):
    """Suggest priority based on wording signals and deadline proximity."""
    combined = f"{title} {description}".lower()
    reasons = []
    score = 1  # 0=low, 1=medium, 2=high, 3=urgent

    if any(w in combined for w in URGENT_WORDS):
        score = max(score, 3)
        reasons.append('urgent keywords detected')
    elif any(w in combined for w in HIGH_WORDS):
        score = max(score, 2)
        reasons.append('high-importance wording')
    elif any(w in combined for w in LOW_WORDS):
        score = min(score, 0)
        reasons.append('low-urgency wording')

    if due_date:
        days_left = (due_date - timezone.localdate()).days
        if days_left <= 1:
            score = 3
            reasons.append('due within 24h' if days_left >= 0 else 'already overdue')
        elif days_left <= 3:
            score = max(score, 2)
            reasons.append(f'due in {days_left} days')
        elif days_left <= 7:
            score = max(score, 1)
            reasons.append(f'due in {days_left} days')
        elif days_left > 14 and score == 1:
            score = 0
            reasons.append('comfortable deadline (>2 weeks)')

    mapping = {0: 'low', 1: 'medium', 2: 'high', 3: 'urgent'}
    reason_text = '; '.join(reasons) if reasons else 'standard task scope'
    return mapping[score], reason_text


def estimate_hours(title: str, description: str = '', category: str = 'General') -> float:
    """Estimate effort in hours using scope keywords and description depth."""
    combined = f"{title} {description}".lower()
    base = {
        'Backend': 3.5,
        'Database': 3.0,
        'Frontend': 3.0,
        'DevOps': 3.5,
        'UI/UX': 2.5,
        'Testing': 2.0,
        'Documentation': 1.5,
        'General': 2.0,
    }.get(category, 2.0)

    if any(w in combined for w in COMPLEX_WORDS):
        base += 3.0
    elif any(w in combined for w in MEDIUM_WORDS):
        base += 1.0
    elif any(w in combined for w in SIMPLE_WORDS):
        base = max(0.5, base - 1.5)

    word_count = len(combined.split())
    if word_count > 35:
        base += 1.5
    elif word_count > 18:
        base += 0.5

    return round(min(24.0, max(0.5, base)) * 2) / 2


def analyze_task_input(title: str, description: str = '', due_date_str: str = ''):
    """Run all offline AI helpers on a task draft and return a suggestion dict."""
    parsed_date = None
    matched_phrase = None

    if due_date_str:
        parsed_date, matched_phrase = parse_natural_date(due_date_str)
    if not parsed_date:
        parsed_date, matched_phrase = parse_natural_date(f"{title} {description}")

    category = detect_category(title, description)
    priority, priority_reason = suggest_priority(title, description, parsed_date)
    hours = estimate_hours(title, description, category)

    return {
        'category': category,
        'priority': priority,
        'priority_reason': priority_reason,
        'estimated_hours': hours,
        'due_date': parsed_date.isoformat() if parsed_date else '',
        'matched_date_phrase': matched_phrase or '',
    }


def generate_standup_and_advice(user, tasks_qs, team_users=None):
    """Generate a daily standup summary and workload balancing advice."""
    today = timezone.localdate()
    yesterday = timezone.now() - timedelta(days=1)

    user_tasks = tasks_qs.filter(assigned_to=user) if user.is_member_role else tasks_qs

    completed_recent = list(
        user_tasks.filter(status='done', completed_at__gte=yesterday).values_list('title', flat=True)[:5]
    )
    in_progress = list(
        user_tasks.filter(status__in=['in_progress', 'review']).values_list('title', 'status')[:6]
    )
    overdue = list(
        user_tasks.filter(due_date__lt=today).exclude(status='done').values_list('title', 'due_date')[:5]
    )
    unassigned_high = tasks_qs.filter(
        assigned_to__isnull=True, priority__in=['high', 'urgent']
    ).exclude(status='done').count()

    standup_lines = [f"Daily Standup for {user.get_full_name() or user.username} ({today.strftime('%b %d, %Y')}):"]
    if completed_recent:
        standup_lines.append("• Completed recently: " + ", ".join(completed_recent))
    else:
        standup_lines.append("• Completed recently: No tasks marked Done in the last 24h.")

    if in_progress:
        formatted = [f"{t} ({'In Progress' if s == 'in_progress' else 'Review'})" for t, s in in_progress]
        standup_lines.append("• Currently active: " + ", ".join(formatted))
    else:
        standup_lines.append("• Currently active: No tasks in progress—pick a To Do item to start.")

    if overdue:
        standup_lines.append(f"• Blockers / Overdue ({len(overdue)}): " + ", ".join(t for t, _ in overdue))
    else:
        standup_lines.append("• Blockers: None—all tasks are on schedule.")

    advice = []
    if overdue:
        advice.append(f"Prioritize {len(overdue)} overdue task(s) before starting new work.")
    if unassigned_high and user.can_manage_projects:
        advice.append(f"{unassigned_high} high/urgent task(s) are currently unassigned—assign them to available members.")

    if team_users is not None:
        loads = list(
            team_users.annotate(
                active_tasks=Count('assigned_tasks', filter=~Q(assigned_tasks__status='done')),
                active_hours=Sum('assigned_tasks__estimated_hours', filter=~Q(assigned_tasks__status='done')),
            ).values('username', 'first_name', 'last_name', 'active_tasks', 'active_hours')
        )
        if loads:
            for item in loads:
                item['active_hours'] = float(item['active_hours'] or 0)
            busiest = max(loads, key=lambda x: (x['active_hours'], x['active_tasks']))
            lightest = min(loads, key=lambda x: (x['active_hours'], x['active_tasks']))
            if busiest['active_tasks'] - lightest['active_tasks'] >= 2 or busiest['active_hours'] - lightest['active_hours'] >= 8:
                b_name = busiest['first_name'] or busiest['username']
                l_name = lightest['first_name'] or lightest['username']
                advice.append(
                    f"Workload imbalance: {b_name} has {busiest['active_tasks']} active tasks ({busiest['active_hours']:.1f}h), "
                    f"while {l_name} has {lightest['active_tasks']} ({lightest['active_hours']:.1f}h). Consider rebalancing."
                )
            else:
                advice.append("Team workload is well-balanced across members.")

    if not advice:
        advice.append("Everything looks steady—keep moving tasks through Review to Done!")

    return {
        'standup': "\n".join(standup_lines),
        'advice': advice,
        'overdue_count': len(overdue),
        'active_count': len(in_progress),
        'done_recent_count': len(completed_recent),
    }
