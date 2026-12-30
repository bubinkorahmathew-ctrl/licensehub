from django.contrib import admin

from .models import SupportTicket


@admin.register(SupportTicket)
class SupportTicketAdmin(admin.ModelAdmin):
    list_display = ("ticket_number", "customer", "category", "subject", "status", "created_at")
    list_filter = ("category", "status")
    search_fields = ("ticket_number", "subject", "customer__company_name_en")
    readonly_fields = ("ticket_number", "created_at", "updated_at")
