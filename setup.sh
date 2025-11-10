#!/bin/bash

set -e

echo "🚀 Starting PostgreSQL + pgvector setup..."

# Step 1: Start Docker Compose
docker compose up -d --no-recreate

# Step 2: Wait for Postgres to be ready
echo "⏳ Waiting for PostgreSQL to start..."
until docker exec postgres-vec pg_isready -U admin -d vectordb > /dev/null 2>&1; do
  sleep 2
done
echo "✅ PostgreSQL is ready."

# Step 3: Enable pgvector extension
echo "🔧 Enabling pgvector extension..."
docker exec -it postgres-vec psql -U admin -d vectordb -c "CREATE EXTENSION IF NOT EXISTS vector;"

# Step 4: Verify extension
echo "📦 Installed extensions:"
docker exec -it postgres-vec psql -U admin -d vectordb -c "\dx"

# Step 5: Create a sample table
echo "🧱 Creating sample table..."
docker exec -it postgres-vec psql -U admin -d vectordb -c "CREATE TABLE IF NOT EXISTS items (id bigserial primary key, embedding vector(3));"

# Step 6: Insert sample data
echo "📥 Inserting sample data..."
docker exec -it postgres-vec psql -U admin -d vectordb -c "INSERT INTO items (embedding) VALUES ('[1,2,3]'), ('[4,5,6]');"

# Step 7: Test vector similarity query
echo "🔍 Testing vector similarity query..."
docker exec -it postgres-vec psql -U admin -d vectordb -c "SELECT * FROM items ORDER BY embedding <=> '[3,1,2]' LIMIT 5;"

echo "✅ Setup completed successfully!"
echo "👉 Connect manually using: docker exec -it postgres-vec psql -U admin -d vectordb"
