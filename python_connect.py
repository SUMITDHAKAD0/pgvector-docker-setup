import psycopg2

conn = psycopg2.connect(
    dbname="vectordb",
    user="admin",
    password="admin123",
    host="localhost",
    port="5432"
)

cur = conn.cursor()
cur.execute("SELECT * FROM items ORDER BY embedding <=> '[3,1,2]' LIMIT 5;")
print(cur.fetchall())
conn.close()
