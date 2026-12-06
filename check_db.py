import sqlite3
conn = sqlite3.connect('data/operational_emobility.sqlite')
cursor = conn.cursor()
cursor.execute('SELECT hub_id, name, parking_capacity, reservation_capacity, reserved_slot_count, data_validity FROM hubs')
print('Hubs:')
for row in cursor.fetchall():
    print(f'  {row}')
cursor.execute('SELECT hub_id, COUNT(*) as cnt, SUM(CASE WHEN status="AVAILABLE" THEN 1 ELSE 0 END) as avail FROM vehicles GROUP BY hub_id')
print('Vehicles:')
for row in cursor.fetchall():
    print(f'  {row}')
cursor.execute('SELECT hub_id, COUNT(*) as cnt, SUM(CASE WHEN status="AVAILABLE" THEN 1 ELSE 0 END) as avail FROM parking_spaces GROUP BY hub_id')
print('Parking spaces:')
for row in cursor.fetchall():
    print(f'  {row}')
cursor.execute('SELECT hub_id, COUNT(*) as cnt, SUM(CASE WHEN status="AVAILABLE" THEN 1 ELSE 0 END) as avail FROM charging_points GROUP BY hub_id')
print('Charging points:')
for row in cursor.fetchall():
    print(f'  {row}')