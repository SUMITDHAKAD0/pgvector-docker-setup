# 🧠 PostgreSQL 17 + pgvector Docker Setup

This repository provides a **ready-to-use Docker setup** for **PostgreSQL 17** with the **pgvector** extension — perfect for **AI**, **embeddings**, and **RAG systems**.

---

## 🚀 Quick Start (Automatic Setup)

### 1️⃣ Clone the repository
```bash
git clone https://github.com/<your-username>/pgvector-docker-setup.git
cd pgvector-docker-setup
```

### 2️⃣ Run the setup script
```bash
bash setup.sh
```

This will automatically:
- Build and start a PostgreSQL 17 container with **pgvector**
- Create the database `vectordb`
- Enable the `pgvector` extension

---

## 🧩 Manual Setup (Step-by-Step)

If you prefer to set it up manually, follow these exact steps 👇

### 🧱 Step 1: Start PostgreSQL + pgvector
```bash
docker compose up -d --no-recreate
```
This will download and run the `pgvector/pgvector:pg17` image.

---

### 🧾 Step 2: Verify container status
```bash
docker ps
```
You should see a container named **postgres-vec** running.

---

### 🧑‍💻 Step 3: Connect to PostgreSQL
```bash
docker exec -it postgres-vec psql -U admin -d vectordb
```

---

### 🧩 Step 4: Enable the pgvector extension
Inside the `psql` shell, run:
```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

✅ Verify installation:
```sql
\dx
```

---

### 🧱 Step 5: Create a sample table
```sql
CREATE TABLE items (
  id bigserial primary key,
  embedding vector(3)
);
```

---

### 📥 Step 6: Insert example embeddings
```sql
INSERT INTO items (embedding) VALUES ('[1,2,3]'), ('[4,5,6]');
```

---

### 🔍 Step 7: Test similarity search
```sql
SELECT * FROM items ORDER BY embedding <=> '[3,1,2]' LIMIT 5;
```

---

### 🧩 Step 8: Verify PostgreSQL version
```sql
SELECT version();
```

---

## 🧹 Cleanup Commands

Stop and remove the container (keep data):
```bash
docker compose down
```

Remove everything including data:
```bash
docker compose down -v
```

---

## 🧠 Connect from Python

### 1️⃣ Install dependencies
```bash
pip install psycopg2
```

### 2️⃣ Run the example script
```bash
python python_connect.py
```

This will connect to your running PostgreSQL container and test vector operations from Python.

---

## 📦 Default Configuration

| Parameter | Value |
|------------|--------|
| **Database Name** | `vectordb` |
| **User** | `admin` |
| **Password** | `admin123` |
| **Container Name** | `postgres-vec` |
| **Port** | `5432` |

---


## 🧩 Notes

- Compatible with **PostgreSQL 17+**
- Preloaded with **pgvector extension**
- Fully Dockerized for easy setup
- Ideal for **AI**, **LLM embeddings**, and **semantic search**