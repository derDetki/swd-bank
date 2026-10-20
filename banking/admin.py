# banking/admin.py
# Stammdaten im Admin pflegbar machen (Bank, Kundengruppe, Kunde, Konten).
# Buchungen, Kontoauszüge und Audit-Einträge zusätzlich zum Nachsehen.
from django.contrib import admin

from banking.models import (
    AuditEntry, Bank, CheckingAccount, CustodyAccount, Customer, CustomerGroup,
    SavingAccount, Statement, Transaction,
)


@admin.register(Bank)
class BankAdmin(admin.ModelAdmin):
    list_display = ("name", "bic", "address")
    search_fields = ("name", "bic")


@admin.register(CustomerGroup)
class CustomerGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "overdraft_limit")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("customer_number", "name", "bank", "group", "user")
    list_filter = ("bank", "group")
    search_fields = ("customer_number", "name")


@admin.register(CheckingAccount)
class CheckingAccountAdmin(admin.ModelAdmin):
    list_display = ("iban", "label", "customer", "balance", "opened_on")
    search_fields = ("iban", "label")


@admin.register(SavingAccount)
class SavingAccountAdmin(admin.ModelAdmin):
    list_display = ("iban", "label", "customer", "reference_account", "balance")
    search_fields = ("iban", "label")


@admin.register(CustodyAccount)
class CustodyAccountAdmin(admin.ModelAdmin):
    list_display = ("iban", "label", "customer", "reference_account", "balance")
    search_fields = ("iban", "label")


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ("executed_at", "account", "amount", "text", "channel")
    list_filter = ("channel",)
    search_fields = ("account__iban", "text")


@admin.register(Statement)
class StatementAdmin(admin.ModelAdmin):
    list_display = ("account", "start_date", "end_date", "opening_balance", "closing_balance")


@admin.register(AuditEntry)
class AuditEntryAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "action", "user", "channel", "amount")
    list_filter = ("action", "channel")

    # Audit-Log darf nicht verändert werden (NFA-03)
    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False