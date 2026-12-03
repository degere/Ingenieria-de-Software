import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from cine_nido.models import ProductoConfiteria

# Update stock for old products
updates = {
    'Cabritas Grandes': {'stock': 100, 'stock_minimo': 10},
    'Cabritas Medianas': {'stock': 100, 'stock_minimo': 10},
    'Combo Cabritas + Bebida': {'stock': 50, 'stock_minimo': 5},
    'Combo Familiar': {'stock': 30, 'stock_minimo': 5},
    'Bebida 500ml': {'stock': 80, 'stock_minimo': 10},
    'Agua Mineral 600ml': {'stock': 80, 'stock_minimo': 10},
    'Nachos con Queso': {'stock': 40, 'stock_minimo': 5},
    'Chocolate Bar': {'stock': 60, 'stock_minimo': 10},
    'Gomitas Acidas': {'stock': 60, 'stock_minimo': 10},
    'Combo Duo (2 Cabritas + 2 Bebidas)': {'stock': 20, 'stock_minimo': 3},
}

for name, vals in updates.items():
    p = ProductoConfiteria.objects.filter(nombre=name).first()
    if p:
        p.stock = vals['stock']
        p.stock_minimo = vals['stock_minimo']
        p.save()
        print(f'Updated {name}: stock={vals["stock"]}')
    else:
        print(f'NOT FOUND: {name}')

print('Done!')