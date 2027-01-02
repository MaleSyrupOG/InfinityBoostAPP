"""Stable account IDs shared by the isolated seed and local session endpoint."""
from app.models import UserRole

PROFILES = {
    "customer": ("900000000000000001", UserRole.CUSTOMER, "Local Customer"),
    "booster": ("900000000000000002", UserRole.BOOSTER, "Local Booster"),
    "booster3": ("900000000000000006", UserRole.BOOSTER, "Local Booster 3"),
    "booster4": ("900000000000000007", UserRole.BOOSTER, "Local Booster 4"),
    "advertiser": ("900000000000000003", UserRole.ADVERTISER, "Local Advertiser"),
    "admin": ("900000000000000004", UserRole.ADMIN, "Local Admin"),
    "booster2": ("900000000000000005", UserRole.BOOSTER, "Local Booster 2"),
}
