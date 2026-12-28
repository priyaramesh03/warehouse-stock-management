from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import UserProfile, UserRole


@receiver(post_save, sender=User)
def create_or_update_user_profile(sender, instance, created, **kwargs):
    role = UserRole.ADMIN if instance.is_superuser else UserRole.WAREHOUSE_STAFF
    profile, profile_created = UserProfile.objects.get_or_create(
        user=instance,
        defaults={"role": role},
    )
    if not profile_created and instance.is_superuser and profile.role != UserRole.ADMIN:
        profile.role = UserRole.ADMIN
        profile.save(update_fields=["role"])


@receiver(post_save, sender=UserProfile)
def synchronize_admin_staff_status(sender, instance, **kwargs):
    user = instance.user

    if instance.role == UserRole.ADMIN:
        if not user.is_staff:
            user.is_staff = True
            user.save(update_fields=["is_staff"])
    elif not user.is_superuser and user.is_staff:
        user.is_staff = False
        user.save(update_fields=["is_staff"])
