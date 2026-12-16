from django.contrib import admin

# Register your models here.
from django.contrib import admin
from .models import (
    Income,
    Expense,
    Task,
    HealthRecord,
    Schedule,
    Notification,
    Profile,MenstrualCycleRecord
)


from .models import AgentRun, ApprovalRequest
from news.admin_tools import LargeTableAdmin

@admin.register(AgentRun)
class AgentRunAdmin(LargeTableAdmin):
    list_display = ("job", "started_at", "ok", "processed", "failed")
    list_filter = ("ok", "job")
    search_fields = ("job", "detail")
    date_hierarchy = "started_at"
    ordering = ("-started_at",)
    list_defer = ("detail",)
    readonly_fields = [f.name for f in AgentRun._meta.fields]

@admin.register(ApprovalRequest)
class ApprovalRequestAdmin(LargeTableAdmin):
    list_display = ("code", "tool", "recipient_name", "status", "created_at")
    list_filter = ("status", "tool")
    search_fields = ("code", "tool", "recipient_name", "recipient_number")
    date_hierarchy = "created_at"
    list_defer = ("body",)

@admin.register(Income)
class IncomeAdmin(LargeTableAdmin):
    ordering = ("-date", "-pk")
    date_hierarchy = "date"
    list_display = ('user', 'source', 'amount', 'date')
    list_filter = ('date', 'source')
    search_fields = ('source', 'notes')


@admin.register(Expense)
class ExpenseAdmin(LargeTableAdmin):
    ordering = ("-date", "-pk")
    date_hierarchy = "date"
    list_display = ('user', 'category', 'amount', 'date')
    list_filter = ('category', 'date')
    search_fields = ('notes', 'category')


@admin.register(Task)
class TaskAdmin(LargeTableAdmin):
    ordering = ("-date", "-pk")
    date_hierarchy = "date"
    list_display = ('user', 'title', 'status', 'priority', 'date')
    list_filter = ('status', 'priority', 'date')
    search_fields = ('title', 'description')


@admin.register(HealthRecord)
class HealthRecordAdmin(LargeTableAdmin):
    ordering = ("-date", "-pk")
    date_hierarchy = "date"
    list_display = ('user', 'date', 'weight', 'exercise_minutes', 'sleep_hours')
    list_filter = ('date',)
    search_fields = ('user__username',)


@admin.register(Schedule)
class ScheduleAdmin(LargeTableAdmin):
    ordering = ("-start_datetime", "-pk")
    date_hierarchy = "start_datetime"
    list_display = ('user', 'title', 'start_datetime', 'end_datetime', 'location', 'reminder_sent')
    list_filter = ('start_datetime', 'reminder_sent')
    search_fields = ('title', 'location')


@admin.register(Notification)
class NotificationAdmin(LargeTableAdmin):
    ordering = ("-created_at", "-pk")
    date_hierarchy = "created_at"
    list_display = ('user', 'message', 'created_at', 'read')
    list_filter = ('read', 'created_at')
    search_fields = ('message',)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'location', 'birth_date')
    search_fields = ('user__username', 'location')


@admin.register(MenstrualCycleRecord)
class MenstrualCycleRecordAdmin(admin.ModelAdmin):
    list_display = ('user', 'start_date', 'end_date', 'flow_level', 'pain_level', 'mood', 'recorded_on')
    list_filter = ('flow_level', 'pain_level', 'start_date')
    search_fields = ('user__username', 'mood', 'symptoms', 'notes')
    date_hierarchy = 'start_date'