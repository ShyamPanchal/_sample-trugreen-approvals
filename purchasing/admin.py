"""Admin for the sample's domain models.

The approval models themselves (matrices, levels, approvers, requests, scope config)
are registered in the admin by the package — visit /admin/ and look for the
"TRUGREEN APPROVALS" section to author matrices and run the "Publish selected version"
action.
"""

from django.contrib import admin

from .models import ExpenseClaim, PurchaseOrder, Site, Vendor


@admin.register(Site)
class SiteAdmin(admin.ModelAdmin):
    list_display = ("code", "name")


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = ("name", "is_blacklisted")
    list_filter = ("is_blacklisted",)


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ("reference", "amount", "site", "vendor")
    list_filter = ("site", "vendor")


@admin.register(ExpenseClaim)
class ExpenseClaimAdmin(admin.ModelAdmin):
    list_display = ("reference", "amount", "site")
    list_filter = ("site",)
