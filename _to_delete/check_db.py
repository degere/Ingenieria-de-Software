import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.db import connection
cursor = connection.cursor()
cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name='cine_nido_productoconfiteria'")
print([row[0] for row in cursor.fetchall()])

# Also check if the migration was applied
cursor.execute("SELECT * FROM django_migrations WHERE app='cine_nido'")
print("\nMigrations:")
for row in cursor.fetchall():
    print(row)
