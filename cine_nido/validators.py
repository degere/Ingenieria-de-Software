"""Validaciones reutilizables: RUT chileno, teléfono y límites de dígitos."""
import re

from django.core.exceptions import ValidationError

# Límites de dígitos de los campos numéricos del sistema
RUT_CUERPO_MIN = 7
RUT_CUERPO_MAX = 8
TELEFONO_DIGITOS = 9
CANTIDAD_MAX_PRODUCTO = 20
ASIENTOS_MAX_POR_COMPRA = 8


def limpiar_rut(valor):
    """Deja solo dígitos y K: '12.345.678-5' -> '123456785'."""
    return re.sub(r"[^0-9kK]", "", valor or "").upper()


def calcular_dv(cuerpo):
    """Dígito verificador (módulo 11) para el cuerpo numérico del RUT."""
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - suma % 11
    if resto == 11:
        return "0"
    if resto == 10:
        return "K"
    return str(resto)


def normalizar_rut(valor):
    """Valida el RUT y lo devuelve como '12345678-5'. Lanza ValidationError si es inválido."""
    rut = limpiar_rut(valor)
    if len(rut) < RUT_CUERPO_MIN + 1:
        raise ValidationError("El RUT ingresado es demasiado corto.")
    cuerpo, dv = rut[:-1], rut[-1]
    if not cuerpo.isdigit():
        raise ValidationError("El RUT solo puede contener números y un dígito verificador (0-9 o K).")
    if len(cuerpo) > RUT_CUERPO_MAX:
        raise ValidationError("El RUT no puede tener más de %d dígitos antes del guion." % RUT_CUERPO_MAX)
    if int(cuerpo) < 1_000_000:
        raise ValidationError("El RUT ingresado no es válido.")
    if calcular_dv(cuerpo) != dv:
        raise ValidationError("El RUT no es válido: el dígito verificador no corresponde.")
    return "%s-%s" % (cuerpo, dv)


def formatear_rut(valor):
    """'12345678-5' -> '12.345.678-5'. Si no es válido, lo devuelve tal cual."""
    try:
        rut = normalizar_rut(valor)
    except ValidationError:
        return valor or ""
    cuerpo, dv = rut.split("-")
    partes = []
    while len(cuerpo) > 3:
        partes.insert(0, cuerpo[-3:])
        cuerpo = cuerpo[:-3]
    partes.insert(0, cuerpo)
    return ".".join(partes) + "-" + dv


def validar_rut(valor):
    """Validador para campos de modelo/formulario."""
    normalizar_rut(valor)


def normalizar_telefono(valor):
    """Acepta '+56 9 1234 5678', '912345678', etc. Devuelve 9 dígitos."""
    digitos = re.sub(r"\D", "", valor or "")
    if digitos.startswith("56") and len(digitos) == TELEFONO_DIGITOS + 2:
        digitos = digitos[2:]
    if len(digitos) != TELEFONO_DIGITOS:
        raise ValidationError("El teléfono debe tener exactamente %d dígitos (ej: 912345678)." % TELEFONO_DIGITOS)
    if digitos[0] == "0":
        raise ValidationError("El teléfono no es válido.")
    return digitos


def validar_telefono(valor):
    if valor:
        normalizar_telefono(valor)
