from django import template

from inventory.permissions import user_has_warehouse_permission


register = template.Library()


@register.simple_tag
def has_warehouse_permission(user, permission):
    return user_has_warehouse_permission(user, permission)
