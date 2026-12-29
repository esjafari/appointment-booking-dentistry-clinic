from django import template

from apps.common.jalali import format_jalali_date_fa
from apps.common.messages import APPOINTMENT_STATUS_LABELS
from apps.web.formatting import format_price, to_persian_digits

register = template.Library()


@register.filter
def persian_digits(value):
    return to_persian_digits(value)


@register.filter
def toman(value):
    return format_price(value)


@register.filter
def jalali_date_fa(value):
    return format_jalali_date_fa(value)


@register.filter
def status_label(value):
    return APPOINTMENT_STATUS_LABELS.get(value, value)
