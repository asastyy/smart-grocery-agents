"""Quantity presentation only. Never changes stored or exported Decimal values."""
from decimal import Decimal, InvalidOperation, localcontext


def format_quantity(value):
    try:
        quantity = Decimal(str(value).replace(',', '.'))
        if not quantity.is_finite():
            return '—'
        if 0 < abs(quantity) < Decimal('0.001'):
            return '<0,001' if quantity > 0 else '>-0,001'
        with localcontext() as context:
            context.prec = max(context.prec, len(quantity.as_tuple().digits) + abs(quantity.as_tuple().exponent) + 4)
            rounded = quantity.quantize(Decimal('0.001'))
        result = format(rounded, 'f').rstrip('0').rstrip('.')
        return (result or '0').replace('.', ',')
    except (InvalidOperation, TypeError, ValueError):
        return '—'
