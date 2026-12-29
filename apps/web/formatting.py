from apps.common.jalali import PERSIAN_DIGITS


def to_persian_digits(value):
    return str(value).translate(PERSIAN_DIGITS)


def format_price(value):
    grouped = f"{int(value):,}".replace(",", "٬")
    return f"{to_persian_digits(grouped)} تومان"
