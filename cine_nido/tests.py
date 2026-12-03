from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import servicios
from .models import Compra, Entrada, Funcion, ProductoConfiteria, UserProfile
from .validators import normalizar_rut, normalizar_telefono

User = get_user_model()


class ValidacionesTests(TestCase):
    def test_rut_valido(self):
        self.assertEqual(normalizar_rut("12.345.678-5"), "12345678-5")
        self.assertEqual(normalizar_rut("6000000k"), "6000000-K")

    def test_rut_invalido(self):
        for malo in ["12.345.678-9", "1-9", "123456789012", "abc", ""]:
            with self.assertRaises(ValidationError, msg=malo):
                normalizar_rut(malo)

    def test_telefono_nueve_digitos(self):
        self.assertEqual(normalizar_telefono("+56 9 1234 5678"), "912345678")
        with self.assertRaises(ValidationError):
            normalizar_telefono("12345")

    def test_registro_rechaza_rut_falso(self):
        r = self.client.post(reverse("registro"), {"nombre": "Ana Pérez", "rut": "12.345.678-9", "telefono": "912345678",
                                                   "correo": "a@b.cl", "clave": "Clave-segura-123", "clave2": "Clave-segura-123"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="a@b.cl").exists())

    def test_registro_ok(self):
        r = self.client.post(reverse("registro"), {"nombre": "Ana Pérez", "rut": "12.345.678-5", "telefono": "912345678",
                                                   "correo": "a@b.cl", "clave": "Clave-segura-123", "clave2": "Clave-segura-123"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(UserProfile.objects.get(usuario__username="a@b.cl").rut, "12345678-5")


class CompraTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("poblar_bd", "--sin-usuarios", verbosity=0)
        cls.funcion = Funcion.objects.filter(fecha_hora__gt=timezone.now()).first()
        cls.user = User.objects.create_user("cliente@x.cl", "cliente@x.cl", "Clave-segura-123", first_name="Ana")
        UserProfile.objects.create(usuario=cls.user, rut="12345678-5", telefono="912345678")

    def _comprar(self, asientos=("A1", "A2"), producto=None, cantidad=2):
        self.client.post(reverse("confiteria"), {"funcion_id": self.funcion.id, "asientos": list(asientos), "tipo_entrada": "general"})
        datos = {}
        if producto:
            datos["producto_%d" % producto.pk] = str(cantidad)
        self.client.post(reverse("pago"), datos)
        return self.client.post(reverse("pagar"), {"correo": "destino@x.cl", "medio": "debito"})

    def test_compra_completa_envia_correo_y_pdf(self):
        self.client.force_login(self.user)
        producto = ProductoConfiteria.objects.get(nombre="Gomitas")
        stock = producto.stock
        r = self._comprar(producto=producto)
        self.assertEqual(r.status_code, 302)
        compra = Compra.objects.get()
        self.assertEqual(compra.total, 2 * self.funcion.precio + 2 * producto.precio_unitario)
        self.assertEqual(compra.entradas.count(), 2)
        producto.refresh_from_db()
        self.assertEqual(producto.stock, stock - 2)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["destino@x.cl"])
        self.assertTrue(mail.outbox[0].attachments[0][1].startswith(b"%PDF"))
        pdf = self.client.get(reverse("comprobante_pdf", args=[compra.id]))
        self.assertEqual(pdf["Content-Type"], "application/pdf")

    def test_no_se_vende_dos_veces_el_mismo_asiento(self):
        self.client.force_login(self.user)
        self._comprar(asientos=("B1",))
        self._comprar(asientos=("B1",))
        self.assertEqual(Entrada.objects.filter(funcion=self.funcion, asiento__fila="B", asiento__numero=1, activa=True).count(), 1)
        self.assertEqual(Compra.objects.count(), 1)

    def test_limite_de_asientos(self):
        self.client.force_login(self.user)
        nueve = ["C%d" % n for n in range(1, 10)]
        self._comprar(asientos=nueve)
        self.assertEqual(Compra.objects.count(), 0)

    def test_cantidad_producto_maxima_20(self):
        self.assertEqual(servicios.leer_cantidades({"producto_1": "99"}), {1: 20})
        self.assertEqual(servicios.leer_cantidades({"producto_1": "123"}), {1: 12})

    def test_reporte_diario_cuadra_y_excluye_anuladas(self):
        self.client.force_login(self.user)
        self._comprar(asientos=("D1",))
        self._comprar(asientos=("D2",))
        servicios.anular_compra(Compra.objects.first(), "prueba")
        r = servicios.reporte_diario(timezone.localdate())
        self.assertTrue(r["cuadra"])
        self.assertEqual(r["num_ventas"], 1)
        self.assertEqual(r["num_anuladas"], 1)
        self.assertEqual(r["total"], self.funcion.precio)
