from app.infrastructure.milvus import ensure_database_and_collection

if __name__ == "__main__":
    ensure_database_and_collection()
    print("Milvus database and collection are ready.")
