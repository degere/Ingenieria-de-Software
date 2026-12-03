import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from cine_nido.models import Pelicula, Funcion, Sala, ProductoConfiteria, Asiento
from django.utils import timezone

print('=== PELICULAS ===')
for p in Pelicula.objects.all():
    print(f'{p.id}: {p.nombre} | estreno: {p.fecha_estreno} | activa: {p.activa} | estado: {p.estado}')

print(f'\nTotal peliculas: {Pelicula.objects.count()}')

print('\n=== SALAS ===')
for s in Sala.objects.all():
    print(f'{s.id}: {s.nombre_sala} | capacidad: {s.capacidad} | asientos: {s.asientos.count()}')

print('\n=== FUNCIONES ===')
for f in Funcion.objects.select_related('pelicula', 'sala').filter(fecha_hora__gte=timezone.now()).order_by('fecha_hora'):
    print(f'{f.id}: {f.pelicula.nombre} | {f.sala.nombre_sala} | {f.fecha_hora}')

print('\n=== PRODUCTOS ===')
for p in ProductoConfiteria.objects.all():
    print(f'{p.id}: {p.nombre} | ${p.precio_unitario} | stock: {p.stock} | disponible: {p.disponible} | stock_bajo: {p.stock_bajo}')