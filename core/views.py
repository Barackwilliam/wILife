# Create your views here.
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login
from django.contrib import messages
from .forms import UserRegisterForm, UserUpdateForm, ProfileUpdateForm
from .models import Notification, Schedule, HealthRecord, Profile
from django.http import JsonResponse
from django.db.models import Sum
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.urls import reverse

from django.contrib.auth.decorators import login_required
from .models import Income, Expense, Task
from .forms import IncomeForm, ExpenseForm, TaskForm,ScheduleForm,HealthRecordForm
from django.db.models import Sum, Count, Avg

from datetime import date, timedelta
from django.http import HttpResponse
import io
import pandas as pd
from xhtml2pdf import pisa
from django.template.loader import render_to_string
import json
from decimal import Decimal


def home(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    return render(request, 'index.html')

from django.db.models import Count, Avg
import json
from datetime import date, timedelta


@login_required
def dashboard(request):
    user = request.user

    # Data retrieval
    incomes = Income.objects.filter(user=user)
    expenses = Expense.objects.filter(user=user)
    tasks = Task.objects.filter(user=user)
    menstrual_records = MenstrualCycleRecord.objects.filter(user=user)

    # Totals
    income_total = incomes.aggregate(total=Sum('amount'))['total'] or Decimal("0")
    expense_total = expenses.aggregate(total=Sum('amount'))['total'] or Decimal("0")
    tasks_pending = tasks.filter(status='pending').count()
    tasks_done = tasks.filter(status='done').count()

    # Health Averages (last 7 days)
    week_ago = date.today() - timedelta(days=7)
    health_avg = HealthRecord.objects.filter(user=user, date__gte=week_ago).aggregate(
        avg_weight=Avg('weight'),
        avg_exercise=Avg('exercise_minutes'),
        avg_sleep=Avg('sleep_hours'),
    )

    # Smart Recommendations
    recommendations = []
    today = date.today()

    # Savings Rate
    if income_total > 0:
        savings_rate = Decimal("100") - ((expense_total / income_total) * Decimal("100"))
        if savings_rate < 10:
            recommendations.append("🚨 Your savings rate is critically low. Aim to keep at least 20% of your income untouched.")
        elif savings_rate >= 50:
            recommendations.append("🧠 Exceptional savings discipline! Consider exploring long-term investment opportunities.")
    else:
        recommendations.append("⚠️ You haven't recorded any income. The dashboard thrives on data—keep it updated!")

    # High Expense Category
    high_exp_cat = expenses.values('category').annotate(total=Sum('amount')).order_by('-total').first()
    if high_exp_cat and expense_total > 0:
        percentage = (Decimal(high_exp_cat['total']) / expense_total) * Decimal("100")
        if percentage >= 30:
            label = dict(Expense.CATEGORY_CHOICES).get(high_exp_cat['category'], high_exp_cat['category'])
            recommendations.append(f"💸 You’re spending over 30% of your total expenses on '{label}'. Review this area for optimization.")

    # Food Spending Spike
    current_week_food = expenses.filter(category='food', date__gte=today - timedelta(days=7)).aggregate(total=Sum('amount'))['total'] or Decimal("0")
    previous_week_food = expenses.filter(category='food', date__lt=today - timedelta(days=7), date__gte=today - timedelta(days=14)).aggregate(total=Sum('amount'))['total'] or Decimal("0")
    if previous_week_food > 0 and current_week_food > previous_week_food * Decimal("1.3"):
        diff = current_week_food - previous_week_food
        recommendations.append(f"🍔 Food spending increased by Tsh.{diff:.2f}/= this week. Is it delivery fatigue or celebrations?")

    # Task Progress
    if tasks_pending > 5:
        recommendations.append("📌 You're juggling many pending tasks. Consider breaking them into smaller sub-goals.")
    elif tasks_pending == 0 and tasks_done > 0:
        recommendations.append("✅ Excellent productivity streak. You’ve cleared all tasks — reward yourself!")

    # Health Monitoring
    if health_avg['avg_sleep'] and health_avg['avg_sleep'] < 6:
        recommendations.append("🌙 Sleep duration is below average. A consistent sleep schedule is crucial for mental clarity.")
    if health_avg['avg_exercise'] and health_avg['avg_exercise'] < 30:
        recommendations.append("💪 You exercised less than 30 minutes daily. Try micro workouts to stay active.")
    if health_avg['avg_weight'] and health_avg['avg_weight'] > 95:
        recommendations.append("⚖️ Your weight is trending high. Track your meals or seek nutritionist support.")

    # Monthly Financial Trend
    month_ago = today - timedelta(days=30)
    income_last_month = incomes.filter(date__gte=month_ago).aggregate(total=Sum('amount'))['total'] or Decimal("0")
    expense_last_month = expenses.filter(date__gte=month_ago).aggregate(total=Sum('amount'))['total'] or Decimal("0")
    if income_last_month and expense_last_month > income_last_month:
        recommendations.append("📉 Your expenses last month exceeded income. If repeated, this leads to debt — revise your strategy.")

    # Menstrual Health
    if menstrual_records.exists():
        heavy_days = menstrual_records.filter(flow_level='heavy').count()
        if heavy_days >= 3:
            recommendations.append("🩸 Multiple heavy flow days recorded. If this persists, consult a health specialist.")
        long_cycles = [r for r in menstrual_records if r.cycle_length() > 35]
        if long_cycles:
            recommendations.append("🔁 Some cycles are unusually long. Irregularity may signal hormonal imbalance.")

    # Task Chart Values
    tasks_total = tasks_pending + tasks_done
    tasks_pending_percent = (tasks_pending / tasks_total) * 100 if tasks_total else 0
    tasks_done_percent = (tasks_done / tasks_total) * 100 if tasks_total else 0

    # Expense vs Income %
    expense_vs_income_percent = float((expense_total / income_total) * Decimal("100")) if income_total > 0 else 0

    # Expense Chart Data
    category_totals = expenses.values('category').annotate(total=Sum('amount'))
    categories = []
    expense_data = []
    for key, label in Expense.CATEGORY_CHOICES:
        categories.append(label)
        total = next((item['total'] for item in category_totals if item['category'] == key), 0)
        expense_data.append(float(total))

    # Base Context
    context = {
        'income_total': income_total,
        'expense_total': expense_total,
        'tasks_pending': tasks_pending,
        'tasks_done': tasks_done,
        'health_avg': health_avg,
        'recommendations': recommendations,
        'tasks_pending_percent': tasks_pending_percent,
        'tasks_done_percent': tasks_done_percent,
        'expense_vs_income_percent': expense_vs_income_percent,
        'categories': json.dumps(categories),
        'expense_data': json.dumps(expense_data),
    }

    # Menstrual Charts (if any)
    if menstrual_records.exists():
        flow_counts = menstrual_records.values('flow_level').annotate(count=Count('flow_level'))
        flow_map = {'light': 'Light', 'medium': 'Medium', 'heavy': 'Heavy'}
        menstrual_flow_labels = [flow_map[k] for k in ['light', 'medium', 'heavy']]
        menstrual_flow_data = [next((c['count'] for c in flow_counts if c['flow_level'] == k), 0) for k in ['light', 'medium', 'heavy']]
        cycle_lengths = menstrual_records.order_by('start_date').values_list('start_date', 'end_date')
        menstrual_cycle_labels = [start.strftime('%b %d') for start, end in cycle_lengths if start and end]
        menstrual_cycle_data = [(end - start).days + 1 for start, end in cycle_lengths if start and end]

        context['menstrual_flow_levels'] = {
            'labels': json.dumps(menstrual_flow_labels),
            'data': json.dumps(menstrual_flow_data),
        }
        context['menstrual_cycle_lengths'] = {
            'labels': json.dumps(menstrual_cycle_labels),
            'data': json.dumps(menstrual_cycle_data),
        }

    return render(request, 'dashboard.html', context)


# CRUD Views for Income

def _paged(request, qs, search_q):
    """Tafuta upande wa server na kata kurasa za 50, ili orodha ndefu isisomwe yote."""
    from django.core.paginator import Paginator
    q = (request.GET.get('q') or '').strip()
    if q:
        qs = qs.filter(search_q(q))
    page = Paginator(qs, 50).get_page(request.GET.get('page'))
    keep = request.GET.copy()
    keep.pop('page', None)
    return page, q, keep.urlencode()


@login_required
def income_list(request):
    from django.db.models import Q
    incomes = Income.objects.filter(user=request.user).order_by('-date', '-id')
    month_start = date.today().replace(day=1)
    top = incomes.values('source').annotate(total=Sum('amount')).order_by('-total').first()
    page, q, qs_page = _paged(request, incomes, lambda t: Q(source__icontains=t) | Q(notes__icontains=t))
    return render(request, 'income_list.html', {
        'incomes': page.object_list,
        'page': page, 'q': q, 'qs_page': qs_page,
        'count': incomes.count(),
        'total': incomes.aggregate(t=Sum('amount'))['t'] or 0,
        'month_total': incomes.filter(date__gte=month_start).aggregate(t=Sum('amount'))['t'] or 0,
        'average': incomes.aggregate(a=Avg('amount'))['a'] or 0,
        'top_source': top,
    })

@login_required
def income_create(request):
    if request.method == 'POST':
        form = IncomeForm(request.POST)
        if form.is_valid():
            income = form.save(commit=False)
            income.user = request.user
            income.save()
            Notification.objects.create(
                user=request.user,
                message=f"New income added: {income.source} - Tsh. {income.amount}"
            )
            messages.success(request, 'Income added successfully.')
            return redirect('income_list')
    else:
        form = IncomeForm()
    return render(request, 'income_form.html', {'form': form})

@login_required
def income_update(request, pk):
    income = get_object_or_404(Income, pk=pk, user=request.user)
    if request.method == 'POST':
        form = IncomeForm(request.POST, instance=income)
        if form.is_valid():
            form.save()
            Notification.objects.create(
                user=request.user,
                message=f"Income updated: {income.source} - Tsh. {income.amount}"
            )
            messages.success(request, 'Income updated successfully.')
            return redirect('income_list')
    else:
        form = IncomeForm(instance=income)
    return render(request, 'income_form.html', {'form': form})

@login_required
def income_delete(request, pk):
    income = get_object_or_404(Income, pk=pk, user=request.user)
    if request.method == 'POST':
        source = income.source
        amount = income.amount
        income.delete()
        Notification.objects.create(
            user=request.user,
            message=f"Income deleted: {source} - Tsh. {amount}"
        )
        messages.success(request, 'Income deleted successfully.')
        return redirect('income_list')
    return render(request, 'income_confirm_delete.html', {'income': income})



@login_required
def expense_list(request):
    from django.db.models import Q
    expenses = Expense.objects.filter(user=request.user).order_by('-date', '-id')
    month_start = date.today().replace(day=1)
    total = expenses.aggregate(t=Sum('amount'))['t'] or 0
    labels = dict(Expense.CATEGORY_CHOICES)
    by_category = [
        {'key': row['category'], 'label': labels.get(row['category'], row['category']),
         'total': row['total'], 'pct': round(float(row['total']) / float(total) * 100) if total else 0}
        for row in expenses.values('category').annotate(total=Sum('amount')).order_by('-total')
    ]
    from .ledger import CATEGORY_SW

    def search(t):
        cats = [k for k, label in Expense.CATEGORY_CHOICES
                if t.lower() in str(label).lower() or t.lower() in CATEGORY_SW.get(k, '').lower()]
        return Q(notes__icontains=t) | Q(category__in=cats)
    page, q, qs_page = _paged(request, expenses, search)
    return render(request, 'expense_list.html', {
        'expenses': page.object_list,
        'page': page, 'q': q, 'qs_page': qs_page,
        'count': expenses.count(),
        'total': total,
        'month_total': expenses.filter(date__gte=month_start).aggregate(t=Sum('amount'))['t'] or 0,
        'by_category': by_category,
    })



@login_required
def expense_create(request):
    if request.method == 'POST':
        form = ExpenseForm(request.POST)
        if form.is_valid():
            expense = form.save(commit=False)
            expense.user = request.user
            expense.save()
            Notification.objects.create(
                user=request.user,
                message=f"New expense added: {expense.category} - Tsh. {expense.amount}"
            )
            messages.success(request, 'Expense added successfully.')
            return redirect('expense_list')
    else:
        form = ExpenseForm()
    return render(request, 'expense_form.html', {'form': form})

@login_required
def expense_update(request, pk):
    expense = get_object_or_404(Expense, pk=pk, user=request.user)
    if request.method == 'POST':
        form = ExpenseForm(request.POST, instance=expense)
        if form.is_valid():
            form.save()
            Notification.objects.create(
                user=request.user,
                message=f"Expense updated: {expense.category} - Tsh. {expense.amount}"
            )
            messages.success(request, 'Expense updated successfully.')
            return redirect('expense_list')
    else:
        form = ExpenseForm(instance=expense)
    return render(request, 'expense_form.html', {'form': form})

@login_required
def expense_delete(request, pk):
    expense = get_object_or_404(Expense, pk=pk, user=request.user)
    if request.method == 'POST':
        category = expense.category
        amount = expense.amount
        expense.delete()
        Notification.objects.create(
            user=request.user,
            message=f"Expense deleted: {category} - Tsh. {amount}"
        )
        messages.success(request, 'Expense deleted successfully.')
        return redirect('expense_list')
    return render(request, 'expense_confirm_delete.html', {'expense': expense})



@login_required
def money_ledger(request):
    """Mapato na matumizi ya mwezi mmoja kwenye jedwali moja: chuja, tafuta, panga, kurasa za 50."""
    from django.core.paginator import Paginator
    from . import ledger
    today = timezone.localdate()
    month = ledger.parse_month(request.GET.get('mwezi'), today)
    data = ledger.month_ledger(request.user, month, kind=request.GET.get('aina', ''),
                              q=request.GET.get('q', ''), category=request.GET.get('kundi', ''),
                              sort=request.GET.get('panga', 'mpya'))
    page = Paginator(data['rows'], ledger.PER_PAGE).get_page(request.GET.get('ukurasa'))
    keep = request.GET.copy()
    keep.pop('ukurasa', None)
    nav_keep = keep.copy()
    nav_keep.pop('mwezi', None)
    return render(request, 'money_ledger.html', {
        **data,
        'page': page,
        'entries': ledger.decorate(page.object_list),
        'month_label': ledger.month_label(month),
        'month_value': month.strftime('%Y-%m'),
        'nav': ledger.month_nav(month, today),
        'kinds': ledger.KINDS,
        'sorts': {k: v[0] for k, v in ledger.SORTS.items()},
        'categories': [(k, ledger.category_label(k)) for k, _ in Expense.CATEGORY_CHOICES],
        'qs_page': keep.urlencode(),
        'qs_nav': nav_keep.urlencode(),
        'today': today,
    })


@login_required
def task_list(request):
    tasks = Task.objects.filter(user=request.user).order_by('-status', 'date')
    pending = tasks.filter(status='pending')
    return render(request, 'task_list.html', {
        'tasks': tasks,
        'pending_count': pending.count(),
        'done_count': tasks.filter(status='done').count(),
        'overdue_count': pending.filter(date__lt=date.today()).count(),
        'today': date.today(),
    })


@login_required
@require_POST
def task_toggle(request, pk):
    task = get_object_or_404(Task, pk=pk, user=request.user)
    task.status = 'pending' if task.status == 'done' else 'done'
    task.save(update_fields=['status'])
    return redirect(request.POST.get('next') or 'task_list')

@login_required
def task_create(request):
    if request.method == 'POST':
        form = TaskForm(request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.user = request.user
            task.save()
            Notification.objects.create(
                user=request.user,
                message=f"New task added: {task.title}"
            )
            messages.success(request, 'Task added successfully.')
            return redirect('task_list')
    else:
        form = TaskForm()
    return render(request, 'task_form.html', {'form': form})

@login_required
def task_update(request, pk):
    task = get_object_or_404(Task, pk=pk, user=request.user)
    if request.method == 'POST':
        form = TaskForm(request.POST, instance=task)
        if form.is_valid():
            form.save()
            Notification.objects.create(
                user=request.user,
                message=f"Task updated: {task.title}"
            )
            messages.success(request, 'Task updated successfully.')
            return redirect('task_list')
    else:
        form = TaskForm(instance=task)
    return render(request, 'task_form.html', {'form': form})

@login_required
def task_delete(request, pk):
    task = get_object_or_404(Task, pk=pk, user=request.user)
    if request.method == 'POST':
        title = task.title
        task.delete()
        Notification.objects.create(
            user=request.user,
            message=f"Task deleted: {title}"
        )
        messages.success(request, 'Task deleted successfully.')
        return redirect('task_list')
    return render(request, 'task_confirm_delete.html', {'task': task})



# HealthRecord CRUD

@login_required
def health_list(request):
    health_records = HealthRecord.objects.filter(user=request.user).order_by('-date')
    recent = list(health_records[:30])[::-1]
    week_ago = date.today() - timedelta(days=7)
    return render(request, 'health_list.html', {
        'health_records': health_records,
        'latest': health_records.first(),
        'week_avg': health_records.filter(date__gte=week_ago).aggregate(
            weight=Avg('weight'), exercise=Avg('exercise_minutes'), sleep=Avg('sleep_hours')),
        'chart_labels': json.dumps([r.date.strftime('%d %b') for r in recent]),
        'chart_weight': json.dumps([float(r.weight) if r.weight is not None else None for r in recent]),
        'chart_sleep': json.dumps([float(r.sleep_hours) if r.sleep_hours is not None else None for r in recent]),
        'chart_exercise': json.dumps([r.exercise_minutes for r in recent]),
    })

@login_required
def health_create(request):
    if request.method == 'POST':
        form = HealthRecordForm(request.POST)
        if form.is_valid():
            health = form.save(commit=False)
            health.user = request.user
            health.save()
            Notification.objects.create(
                user=request.user,
                message=f"New health record added for date {health.date}"
            )
            messages.success(request, 'Health record added successfully.')
            return redirect('health_list')
    else:
        form = HealthRecordForm()
    return render(request, 'health_form.html', {'form': form})

@login_required
def health_update(request, pk):
    health = get_object_or_404(HealthRecord, pk=pk, user=request.user)
    if request.method == 'POST':
        form = HealthRecordForm(request.POST, instance=health)
        if form.is_valid():
            form.save()
            Notification.objects.create(
                user=request.user,
                message=f"Health record updated for date {health.date}"
            )
            messages.success(request, 'Health record updated successfully.')
            return redirect('health_list')
    else:
        form = HealthRecordForm(instance=health)
    return render(request, 'health_form.html', {'form': form})

@login_required
def health_delete(request, pk):
    health = get_object_or_404(HealthRecord, pk=pk, user=request.user)
    if request.method == 'POST':
        date_val = health.date
        health.delete()
        Notification.objects.create(
            user=request.user,
            message=f"Health record deleted for date {date_val}"
        )
        messages.success(request, 'Health record deleted successfully.')
        return redirect('health_list')
    return render(request, 'health_confirm_delete.html', {'health': health})


@login_required
def schedule_list(request):
    schedules = Schedule.objects.filter(user=request.user).order_by('start_datetime')
    now = timezone.now()
    return render(request, 'schedule_list.html', {
        'schedules': schedules,
        'upcoming': schedules.filter(end_datetime__gte=now),
        'past': schedules.filter(end_datetime__lt=now).order_by('-start_datetime')[:20],
        'reminders_pending': schedules.filter(reminder_datetime__gte=now, reminder_sent=False).count(),
    })

@login_required
def schedule_create(request):
    if request.method == 'POST':
        form = ScheduleForm(request.POST)
        if form.is_valid():
            schedule = form.save(commit=False)
            schedule.user = request.user
            schedule.save()
            Notification.objects.create(
                user=request.user,
                message=f"New schedule added: {schedule.title} on {schedule.start_datetime.strftime('%Y-%m-%d')}"
            )
            messages.success(request, 'Schedule added successfully.')
            return redirect('schedule_list')
    else:
        form = ScheduleForm()
    return render(request, 'schedule_form.html', {'form': form})

@login_required
def schedule_update(request, pk):
    schedule = get_object_or_404(Schedule, pk=pk, user=request.user)
    if request.method == 'POST':
        form = ScheduleForm(request.POST, instance=schedule)
        if form.is_valid():
            form.save()
            Notification.objects.create(
                user=request.user,
                message=f"Schedule updated: {schedule.title} on {schedule.start_datetime.strftime('%Y-%m-%d')}"
            )
            messages.success(request, 'Schedule updated successfully.')
            return redirect('schedule_list')
    else:
        form = ScheduleForm(instance=schedule)
    return render(request, 'schedule_form.html', {'form': form})

@login_required
def schedule_delete(request, pk):
    schedule = get_object_or_404(Schedule, pk=pk, user=request.user)
    if request.method == 'POST':
        title = schedule.title
        schedule.delete()
        Notification.objects.create(
            user=request.user,
            message=f"Schedule deleted: {title}"
        )
        messages.success(request, 'Schedule deleted successfully.')
        return redirect('schedule_list')
    return render(request, 'schedule_confirm_delete.html', {'schedule': schedule})


# Repeat similar CRUD views for Expense and Task (omitted here for brevity)

# Export reports as Excel


@login_required
def export_excel(request):
    user = request.user
    incomes = Income.objects.filter(user=user).values('amount', 'source', 'date', 'notes')
    expenses = Expense.objects.filter(user=user).values('amount', 'category', 'date', 'notes')
    tasks = Task.objects.filter(user=user).values('title', 'description', 'status', 'date', 'priority')
    health = HealthRecord.objects.filter(user=user).values('date', 'weight', 'exercise_minutes', 'sleep_hours')
    schedules = Schedule.objects.filter(user=user).values('title', 'description', 'start_datetime', 'end_datetime', 'location')

    def frame(rows):
        # Excel cannot store timezone-aware datetimes; write them as local time.
        df = pd.DataFrame(list(rows))
        for col in df.columns:
            if isinstance(df[col].dtype, pd.DatetimeTZDtype):
                df[col] = df[col].dt.tz_convert(timezone.get_current_timezone_name()).dt.tz_localize(None)
        return df

    # Build in memory: a shared file on disk could hand one user's report to another.
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
        frame(incomes).to_excel(writer, sheet_name='Incomes', index=False)
        frame(expenses).to_excel(writer, sheet_name='Expenses', index=False)
        frame(tasks).to_excel(writer, sheet_name='Tasks', index=False)
        frame(health).to_excel(writer, sheet_name='Health', index=False)
        frame(schedules).to_excel(writer, sheet_name='Schedule', index=False)

    response = HttpResponse(buffer.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=report.xlsx'
    return response

# Export reports as PDF

@login_required
def export_pdf(request):
    user = request.user
    
    # Data querysets
    incomes = Income.objects.filter(user=user).order_by('-date')
    expenses = Expense.objects.filter(user=user).order_by('-date')
    tasks = Task.objects.filter(user=user).order_by('-date')
    health = HealthRecord.objects.filter(user=user).order_by('-date')
    schedules = Schedule.objects.filter(user=user).order_by('start_datetime')
    menstrual = MenstrualCycleRecord.objects.filter(user=user).order_by('-start_date')
    notifications = Notification.objects.filter(user=user).order_by('-created_at')
    profile = Profile.objects.filter(user=user).first()

    # Summary calculations
    income_total = incomes.aggregate(total=Sum('amount'))['total'] or 0
    expense_total = expenses.aggregate(total=Sum('amount'))['total'] or 0
    tasks_pending = tasks.filter(status='pending').count()
    tasks_done = tasks.filter(status='done').count()

    # Prepare context for template
    context = {
        'user': user,
        'profile': profile,
        'incomes': incomes,
        'expenses': expenses,
        'tasks': tasks,
        'health': health,
        'schedules': schedules,
        'menstrual': menstrual,
        'notifications': notifications,
        # summary
        'income_total': income_total,
        'expense_total': expense_total,
        'tasks_pending': tasks_pending,
        'tasks_done': tasks_done,
    }

    # Render html content using your beautiful template
    html = render_to_string('report_pdf.html', context)

    # Create PDF response
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="user_report.pdf"'

    pisa_status = pisa.CreatePDF(html, dest=response)
    if pisa_status.err:
        return HttpResponse('Error generating PDF', status=500)
    return response


    
def register(request):
    if request.method == 'POST':
        form = UserRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Registration successful.')
            return redirect('dashboard')
    else:
        form = UserRegisterForm()
    return render(request, 'register.html', {'form': form})

@login_required
def notifications_list(request):
    notifications = Notification.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'notifications.html', {'notifications': notifications})

@login_required
def mark_notification_read(request, pk):
    notification = get_object_or_404(Notification, pk=pk, user=request.user)
    notification.read = True
    notification.save()
    return redirect('notifications_list')

@login_required
def notification_delete(request, pk):
    notification = get_object_or_404(Notification, pk=pk, user=request.user)
    notification.delete()
    return redirect('notifications_list')

from datetime import datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from .models import Schedule

@login_required
def calendar_view(request):
    events = []
    for s in Schedule.objects.filter(user=request.user):
        events.append({
            'title': s.title,
            'start': timezone.localtime(s.start_datetime).replace(microsecond=0).isoformat(),
            'end': timezone.localtime(s.end_datetime).replace(microsecond=0).isoformat(),
            'url': reverse('schedule_update', args=[s.pk]),
            'kind': 'event',
            'location': s.location or '',
        })
    for t in Task.objects.filter(user=request.user):
        events.append({
            'title': t.title,
            'start': t.date.isoformat(),
            'allDay': True,
            'url': reverse('task_update', args=[t.pk]),
            'kind': 'task-done' if t.status == 'done' else f'task-{t.priority}',
            'location': '',
        })

    return render(request, 'calendar.html', {'events': events})

 
 
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .forms import UserUpdateForm, ProfileUpdateForm

@login_required
def profile(request):
    if request.method == 'POST':
        user_form = UserUpdateForm(request.POST, instance=request.user)
        profile_form = ProfileUpdateForm(request.POST, instance=request.user.profile)
        if user_form.is_valid() and profile_form.is_valid():
            user_form.save()
            profile_form.save()
            messages.success(request, 'Your profile has been updated successfully.')
            return redirect('profile')
    else:
        user_form = UserUpdateForm(instance=request.user)
        profile_form = ProfileUpdateForm(instance=request.user.profile)

    context = {
        'user_form': user_form,
        'profile_form': profile_form,
    }
    return render(request, 'profile.html', context)


from django.views.decorators.http import require_POST



def toggle_dark_mode(request):
    current = request.COOKIES.get('theme', 'light')
    new_theme = 'dark' if current == 'light' else 'light'
    response = JsonResponse({'theme': new_theme})
    response.set_cookie('theme', new_theme, max_age=365*24*60*60)
    return response


from django.contrib.auth import logout
from django.contrib import messages
from django.views.decorators.http import require_POST

@login_required
@require_POST
def logout_view(request):
    """
    Log out the current user and redirect to login page with a success message.
    Only accepts POST requests for security.
    """
    logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect('login')  # Replace 'login' with your login URL name

from django.contrib.auth.views import PasswordResetView
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.models import User
from django import forms
from django.core.exceptions import ValidationError


class CustomPasswordResetForm(PasswordResetForm):

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if not User.objects.filter(email__iexact=email, is_active=True).exists():
            raise ValidationError("No user is registered with this email address.")
        return email

class CustomPasswordResetView(PasswordResetView):
    form_class = CustomPasswordResetForm
    template_name = 'password_reset.html'
    email_template_name = 'password_reset_email.html'
    subject_template_name = 'password_reset_subject.txt'
    success_url = '/password-reset/done/'


from .models import MenstrualCycleRecord
from .forms import MenstrualCycleForm
from django.contrib.auth.decorators import login_required

@login_required
def menstrual_list(request):
    records = MenstrualCycleRecord.objects.filter(user=request.user)
    starts = sorted(r.start_date for r in records)
    gaps = [(b - a).days for a, b in zip(starts, starts[1:]) if 15 <= (b - a).days <= 60]
    avg_cycle = round(sum(gaps) / len(gaps)) if gaps else 28
    avg_period = round(sum(r.cycle_length() for r in records) / len(records)) if records else None
    next_start = starts[-1] + timedelta(days=avg_cycle) if starts else None
    return render(request, 'menstrual_list.html', {
        'records': records,
        'avg_cycle': avg_cycle,
        'avg_period': avg_period,
        'last_start': starts[-1] if starts else None,
        'next_start': next_start,
        'days_to_next': (next_start - date.today()).days if next_start else None,
        'cycle_estimated': not gaps,
    })

@login_required
def menstrual_create(request):
    if request.method == 'POST':
        form = MenstrualCycleForm(request.POST)
        if form.is_valid():
            record = form.save(commit=False)
            record.user = request.user
            record.save()
            return redirect('menstrual_list')
    else:
        form = MenstrualCycleForm()
    return render(request, 'menstrual_form.html', {'form': form})



from datetime import timedelta

@login_required
def menstrual_calendar(request):
    records = MenstrualCycleRecord.objects.filter(user=request.user).order_by('start_date')
    events = []

    for record in records:
        # Period days
        events.append({
            'title': 'Period',
            'start': record.start_date.isoformat(),
            'end': (record.end_date + timedelta(days=1)).isoformat(),
            'type': 'period',
            'flow_level': record.flow_level,
            'pain_level': record.pain_level,
            'mood': record.mood,
            'symptoms': record.symptoms,
            'notes': record.notes
        })

        # Predicted Ovulation (day 14 from start)
        ovulation_day = record.start_date + timedelta(days=14)
        events.append({
            'title': 'Ovulation (est.)',
            'start': ovulation_day.isoformat(),
            'type': 'ovulation'
        })

        # Safe Days: days before ovulation (e.g. days 5–9)
        for i in range(5, 10):
            safe_day = record.start_date + timedelta(days=i)
            events.append({
                'title': 'Lower fertility',
                'start': safe_day.isoformat(),
                'type': 'safe'
            })

        # Danger Days: around ovulation (e.g. days 12–16)
        for i in range(12, 17):
            danger_day = record.start_date + timedelta(days=i)
            events.append({
                'title': 'Fertile window',
                'start': danger_day.isoformat(),
                'type': 'danger'
            })

    context = {
        'events': events
    }
    return render(request, 'menstrual_calendar.html', context)


@login_required
def menstrual_update(request, pk):
    record = get_object_or_404(MenstrualCycleRecord, pk=pk, user=request.user)
    
    if request.method == 'POST':
        form = MenstrualCycleForm(request.POST, instance=record)
        if form.is_valid():
            form.save()
            messages.success(request, 'Record updated successfully!')
            return redirect('menstrual_list')
    else:
        form = MenstrualCycleForm(instance=record)

    return render(request, 'menstrual_form.html', {'form': form})


@login_required
def menstrual_delete(request, pk):
    record = get_object_or_404(MenstrualCycleRecord, pk=pk, user=request.user)
    if request.method == 'POST':
        record.delete()
        return redirect('menstrual_list')
    return render(request, 'menstrual_confirm_delete.html', {'record': record})

# ─── Goal Views ──────────────────────────────────────────────────────────────

from .models import Goal, GoalMilestone, GoalUpdate
from .forms import GoalForm, GoalUpdateForm, GoalMilestoneForm
from django.utils import timezone as tz


def _savings_cards(user):
    """Debts carried from last month, shown first on the goals page, plus this month's state per goal."""
    from core import savings
    debts, months = [], {}
    for goal in Goal.objects.filter(user=user, kind=Goal.KIND_MONTHLY_SAVINGS, status='active'):
        rows = savings.ledger(goal)
        if not rows:
            continue
        month = rows[-1]
        months[goal.pk] = month
        savings.sync(goal)
        if month.debt_in > 0:
            debts.append({'goal': goal, 'month': month, 'from_label': rows[-2].label if len(rows) > 1 else '',
                          'percent': int(month.debt_paid / month.debt_in * 100)})
    return debts, months


@login_required
def goal_list(request):
    debts, savings_months = _savings_cards(request.user)
    goals = Goal.objects.filter(user=request.user)

    # Stats
    active = goals.filter(status='active').count()
    completed = goals.filter(status='completed').count()
    overdue = [g for g in goals.filter(status='active') if g.is_overdue()]

    # Category filter
    category = request.GET.get('category', '')
    status_filter = request.GET.get('status', '')
    if category:
        goals = goals.filter(category=category)
    if status_filter:
        goals = goals.filter(status=status_filter)

    goals = list(goals)
    for g in goals:
        g.month = savings_months.get(g.pk)

    context = {
        'goals': goals,
        'active_count': active,
        'completed_count': completed,
        'overdue_count': len(overdue),
        'categories': Goal.CATEGORY_CHOICES,
        'selected_category': category,
        'selected_status': status_filter,
        'debts': debts,
        'savings_months': savings_months,
    }
    return render(request, 'goal_list.html', context)


@login_required
def goal_create(request):
    if request.method == 'POST':
        form = GoalForm(request.POST)
        if form.is_valid():
            goal = form.save(commit=False)
            goal.user = request.user
            goal.save()
            from core import savings
            savings.sync(goal)
            messages.success(request, 'Goal created successfully!')
            return redirect('goal_list')
    else:
        form = GoalForm()
    return render(request, 'goal_form.html', {'form': form, 'action': 'Create'})


@login_required
def goal_update(request, pk):
    goal = get_object_or_404(Goal, pk=pk, user=request.user)
    if request.method == 'POST':
        form = GoalForm(request.POST, instance=goal)
        if form.is_valid():
            from core import savings
            savings.sync(form.save())
            messages.success(request, 'Goal updated!')
            return redirect('goal_detail', pk=pk)
    else:
        form = GoalForm(instance=goal)
    return render(request, 'goal_form.html', {'form': form, 'action': 'Edit', 'goal': goal})


@login_required
def goal_delete(request, pk):
    goal = get_object_or_404(Goal, pk=pk, user=request.user)
    if request.method == 'POST':
        goal.delete()
        messages.success(request, 'Goal deleted.')
        return redirect('goal_list')
    return render(request, 'goal_confirm_delete.html', {'goal': goal})


@login_required
def goal_detail(request, pk):
    goal = get_object_or_404(Goal, pk=pk, user=request.user)
    updates = goal.updates.all()
    milestones = goal.milestones.all()

    # Chart data — last 10 updates
    chart_dates = [str(u.date) for u in updates[:10]][::-1]
    chart_values = [float(u.value) for u in updates[:10]][::-1]

    # Forms
    update_form = GoalUpdateForm(initial={'date': timezone.now().date()})
    milestone_form = GoalMilestoneForm()

    history = []
    if goal.is_monthly_savings:
        from core import savings
        savings.sync(goal)
        history = savings.ledger(goal)[::-1]
        chart_dates = json.dumps([m.label for m in history[::-1]][-12:])
        chart_values = json.dumps([float(m.saved) for m in history[::-1]][-12:])
    else:
        chart_dates, chart_values = json.dumps(chart_dates), json.dumps(chart_values)

    context = {
        'goal': goal,
        'history': history,
        'this_month': history[0] if history else None,
        'updates': updates,
        'milestones': milestones,
        'update_form': update_form,
        'milestone_form': milestone_form,
        'chart_dates': chart_dates,
        'chart_values': chart_values,
    }
    return render(request, 'goal_detail.html', context)


@login_required
def goal_add_update(request, pk):
    goal = get_object_or_404(Goal, pk=pk, user=request.user)
    if goal.is_monthly_savings:
        messages.info(request, 'This goal updates itself from your income and expenses.')
        return redirect('goal_detail', pk=pk)
    if request.method == 'POST':
        form = GoalUpdateForm(request.POST)
        if form.is_valid():
            update = form.save(commit=False)
            update.goal = goal
            update.save()
            # Update goal's current_value to latest entry
            goal.current_value = update.value
            # Auto-complete if reached target
            if goal.target_value and goal.current_value >= goal.target_value:
                goal.status = 'completed'
                messages.success(request, '🎉 Goal completed! Congratulations!')
            else:
                messages.success(request, 'Progress updated!')
            goal.save()
    return redirect('goal_detail', pk=pk)


@login_required
def goal_add_milestone(request, pk):
    goal = get_object_or_404(Goal, pk=pk, user=request.user)
    if request.method == 'POST':
        form = GoalMilestoneForm(request.POST)
        if form.is_valid():
            milestone = form.save(commit=False)
            milestone.goal = goal
            milestone.save()
            messages.success(request, 'Milestone added!')
    return redirect('goal_detail', pk=pk)


@login_required
def goal_toggle_milestone(request, pk, milestone_pk):
    goal = get_object_or_404(Goal, pk=pk, user=request.user)
    milestone = get_object_or_404(GoalMilestone, pk=milestone_pk, goal=goal)
    milestone.is_completed = not milestone.is_completed
    milestone.completed_at = tz.now() if milestone.is_completed else None
    milestone.save()
    return redirect('goal_detail', pk=pk)


# ─── Dashboard Preferences Views ────────────────────────────────────────────

from .models import DashboardPreference
import json as _json

ALL_WIDGETS = [
    {'key': 'finance',        'label': 'Finance Summary',      'icon': 'bi-cash-stack',    'color': 'success'},
    {'key': 'tasks',          'label': 'Tasks Overview',        'icon': 'bi-check2-square', 'color': 'primary'},
    {'key': 'health',         'label': 'Health Insights',       'icon': 'bi-heart-pulse',   'color': 'danger'},
    {'key': 'goals',          'label': 'Goals Progress',        'icon': 'bi-trophy',        'color': 'warning'},
    {'key': 'expense_chart',  'label': 'Expense Chart',         'icon': 'bi-bar-chart',     'color': 'info'},
    {'key': 'schedule',       'label': 'Upcoming Schedule',     'icon': 'bi-calendar-event','color': 'secondary'},
    {'key': 'recommendations','label': 'Smart Recommendations', 'icon': 'bi-lightbulb',     'color': 'warning'},
    {'key': 'menstrual',      'label': 'Menstrual Tracker',     'icon': 'bi-calendar-heart','color': 'pink'},
    {'key': 'net_worth',      'label': 'Net Worth',             'icon': 'bi-bank',          'color': 'success'},
]

DEFAULT_ORDER = [w['key'] for w in ALL_WIDGETS]


def _get_or_create_prefs(user):
    prefs, _ = DashboardPreference.objects.get_or_create(user=user)
    return prefs


@login_required
def dashboard(request):
    user = request.user

    # ── Preferences ──────────────────────────────────────────────────────────
    prefs = _get_or_create_prefs(user)
    widget_order = prefs.get_widget_order() or DEFAULT_ORDER
    hidden = prefs.get_hidden_widgets()

    # Ensure new widgets not in saved order are appended
    for w in DEFAULT_ORDER:
        if w not in widget_order:
            widget_order.append(w)

    # ── Data ─────────────────────────────────────────────────────────────────
    from .models import MenstrualCycleRecord, Goal
    incomes  = Income.objects.filter(user=user)
    expenses = Expense.objects.filter(user=user)
    tasks    = Task.objects.filter(user=user)
    menstrual_records = MenstrualCycleRecord.objects.filter(user=user)
    goals    = Goal.objects.filter(user=user, status='active') if 'goals' not in hidden else Goal.objects.none()

    income_total  = incomes.aggregate(total=Sum('amount'))['total']  or Decimal('0')
    expense_total = expenses.aggregate(total=Sum('amount'))['total'] or Decimal('0')
    net_worth     = income_total - expense_total

    tasks_pending = tasks.filter(status='pending').count()
    tasks_done    = tasks.filter(status='done').count()
    tasks_total   = tasks_pending + tasks_done
    tasks_pending_percent = (tasks_pending / tasks_total * 100) if tasks_total else 0
    tasks_done_percent    = (tasks_done    / tasks_total * 100) if tasks_total else 0

    week_ago   = date.today() - timedelta(days=7)
    health_avg = HealthRecord.objects.filter(user=user, date__gte=week_ago).aggregate(
        avg_weight=Avg('weight'),
        avg_exercise=Avg('exercise_minutes'),
        avg_sleep=Avg('sleep_hours'),
    )

    expense_vs_income_percent = float(
        (expense_total / income_total) * Decimal('100')
    ) if income_total > 0 else 0

    # Expense chart data
    category_totals = expenses.values('category').annotate(total=Sum('amount'))
    categories, expense_data = [], []
    for key, label in Expense.CATEGORY_CHOICES:
        categories.append(label)
        expense_data.append(float(
            next((i['total'] for i in category_totals if i['category'] == key), 0)
        ))

    # Upcoming schedule (next 7 days)
    from django.utils import timezone as _tz
    now = _tz.now()
    upcoming_schedule = Schedule.objects.filter(
        user=user,
        start_datetime__gte=now,
        start_datetime__lte=now + timedelta(days=7)
    ).order_by('start_datetime')[:5]

    # Goals summary
    goals_list = list(goals[:4])

    # Recommendations
    recommendations = []
    today = date.today()
    if income_total > 0:
        savings_rate = Decimal('100') - ((expense_total / income_total) * Decimal('100'))
        if savings_rate < 10:
            recommendations.append('🚨 Savings rate critically low. Aim for at least 20%.')
        elif savings_rate >= 50:
            recommendations.append('🧠 Exceptional savings! Consider long-term investments.')
    else:
        recommendations.append('⚠️ No income recorded yet. Keep your data updated!')

    high_exp_cat = expenses.values('category').annotate(total=Sum('amount')).order_by('-total').first()
    if high_exp_cat and expense_total > 0:
        pct = (Decimal(high_exp_cat['total']) / expense_total) * Decimal('100')
        if pct >= 30:
            lbl = dict(Expense.CATEGORY_CHOICES).get(high_exp_cat['category'], '')
            recommendations.append(f"💸 Over 30% of expenses on '{lbl}'. Review this area.")

    if tasks_pending > 5:
        recommendations.append('📌 Many pending tasks. Break them into smaller goals.')
    elif tasks_pending == 0 and tasks_done > 0:
        recommendations.append('✅ All tasks cleared — reward yourself!')

    if health_avg['avg_sleep'] and health_avg['avg_sleep'] < 6:
        recommendations.append('🌙 Sleep below 6hrs/night. Prioritise rest.')
    if health_avg['avg_exercise'] and health_avg['avg_exercise'] < 30:
        recommendations.append('💪 Less than 30 min exercise/day. Try micro-workouts.')

    month_ago = today - timedelta(days=30)
    inc_m = incomes.filter(date__gte=month_ago).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    exp_m = expenses.filter(date__gte=month_ago).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    if inc_m and exp_m > inc_m:
        recommendations.append('📉 Last month expenses exceeded income. Revise your budget.')

    if menstrual_records.exists():
        if menstrual_records.filter(flow_level='heavy').count() >= 3:
            recommendations.append('🩸 Multiple heavy flow days. Consider consulting a specialist.')

    # Menstrual chart data
    menstrual_flow_levels = menstrual_cycle_lengths = None
    if menstrual_records.exists():
        flow_counts = menstrual_records.values('flow_level').annotate(count=Count('flow_level'))
        flow_map = {'light': 'Light', 'medium': 'Medium', 'heavy': 'Heavy'}
        menstrual_flow_levels = {
            'labels': _json.dumps([flow_map[k] for k in ['light', 'medium', 'heavy']]),
            'data':   _json.dumps([next((c['count'] for c in flow_counts if c['flow_level'] == k), 0) for k in ['light', 'medium', 'heavy']]),
        }
        cl = menstrual_records.order_by('start_date').values_list('start_date', 'end_date')
        menstrual_cycle_lengths = {
            'labels': _json.dumps([s.strftime('%b %d') for s, e in cl if s and e]),
            'data':   _json.dumps([(e - s).days + 1 for s, e in cl if s and e]),
        }

    # Cash flow — last 6 months
    flow_labels, flow_in, flow_out = [], [], []
    first = today.replace(day=1)
    for back in range(5, -1, -1):
        y, m = first.year, first.month - back
        while m <= 0:
            m += 12
            y -= 1
        start = date(y, m, 1)
        end = date(y + (m == 12), m % 12 + 1, 1)
        flow_labels.append(start.strftime('%b'))
        flow_in.append(float(incomes.filter(date__gte=start, date__lt=end).aggregate(t=Sum('amount'))['t'] or 0))
        flow_out.append(float(expenses.filter(date__gte=start, date__lt=end).aggregate(t=Sum('amount'))['t'] or 0))

    # Mapato na matumizi kwa kila mwezi (tarehe 1 hadi mwisho wa mwezi)
    from .savings import monthly_statement
    show_all_months = request.GET.get('miezi') == 'zote'
    try:
        statement_year = int(request.GET.get('mwaka') or 0) or None
    except ValueError:
        statement_year = None
    statement = monthly_statement(user, months=None if show_all_months else 12, year=statement_year)
    if statement_year not in statement.get('years', []):
        statement_year = None

    hour = _tz.localtime(now).hour
    greeting = 'Habari za asubuhi' if hour < 12 else 'Habari za mchana' if hour < 17 else 'Habari za jioni'
    focus_tasks = list(tasks.filter(status='pending', date__lte=today).order_by('date')[:5])
    month_in = flow_in[-1]
    month_out = flow_out[-1]

    context = {
        'greeting': greeting,
        'today': today,
        'focus_tasks': focus_tasks,
        'month_in': month_in,
        'month_out': month_out,
        'month_net': month_in - month_out,
        'flow_labels': _json.dumps(flow_labels),
        'flow_in': _json.dumps(flow_in),
        'flow_out': _json.dumps(flow_out),
        'statement': statement,
        'show_all_months': show_all_months and not statement_year,
        'statement_year': statement_year,
        # widget layout
        'widget_order':  widget_order,
        'hidden_widgets': hidden,
        'all_widgets':   ALL_WIDGETS,
        'prefs':         prefs,
        # finance
        'income_total':  income_total,
        'expense_total': expense_total,
        'net_worth':     net_worth,
        'expense_vs_income_percent': expense_vs_income_percent,
        'categories':    _json.dumps(categories),
        'expense_data':  _json.dumps(expense_data),
        # tasks
        'tasks_pending':         tasks_pending,
        'tasks_done':            tasks_done,
        'tasks_pending_percent': tasks_pending_percent,
        'tasks_done_percent':    tasks_done_percent,
        # health
        'health_avg': health_avg,
        # goals
        'goals_list': goals_list,
        # schedule
        'upcoming_schedule': upcoming_schedule,
        # recommendations
        'recommendations': recommendations,
        # menstrual
        'menstrual_flow_levels':  menstrual_flow_levels,
        'menstrual_cycle_lengths': menstrual_cycle_lengths,
    }
    return render(request, 'dashboard.html', context)


@login_required
def dashboard_save_prefs(request):
    """AJAX endpoint — saves widget order, visibility, layout, accent."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    try:
        data  = _json.loads(request.body)
        prefs = _get_or_create_prefs(request.user)
        if 'order' in data:
            prefs.widget_order   = _json.dumps(data['order'])
        if 'hidden' in data:
            prefs.hidden_widgets = _json.dumps(data['hidden'])
        if 'layout' in data and data['layout'] in ('default', 'compact', 'wide'):
            prefs.layout = data['layout']
        if 'accent' in data and data['accent'] in ('blue', 'green', 'purple', 'orange'):
            prefs.accent_color = data['accent']
        prefs.save()
        return JsonResponse({'status': 'ok'})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)