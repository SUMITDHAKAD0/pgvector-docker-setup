import os
import json  # For cmetadata parsing
from typing import List, Optional, Union, Dict, Any

from sqlalchemy import create_engine, text
from langchain_postgres import PGVector
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_classic.retrievers import EnsembleRetriever
from langchain_community.retrievers import BM25Retriever
from src.logging.logging_config import logger 

from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()


class PGVectorVectorStoreManager:
    """
    Production-grade PGVector manager with DB-based BM25 caching (invalidates on add/delete).
    Full hybrid: BM25 (keyword) + similarity (semantic) + MMR (diversity).
    """

    COLLECTION_TABLE = "langchain_pg_collection"
    EMBEDDINGS_TABLE = "langchain_pg_embedding"

    def __init__(self, embeddings: Embeddings):
        self.connection_string = os.getenv("PGVECTOR_CONNECTION_STRING")
        self.embeddings = embeddings
        self._engine = create_engine(os.getenv("PGVECTOR_CONNECTION_STRING").replace("+psycopg2", ""))
        self._bm25_cache = {}  # Dict[str, BM25Retriever]: Per-collection cache

    def _build_final_name(self, collection_name: str, user_id: Optional[str] = None) -> str:
        return f"{user_id}_{collection_name}" if user_id else collection_name


    def _create_documents(
            self, documents: Union[List[str], List[Document]],
            metadata_list: Optional[List[dict]] = None, 
            user_id: Optional[str] = None
        ) -> List[Document]:
        if isinstance(documents, list) and documents and isinstance(documents[0], Document):
            docs = documents.copy()
            if user_id:
                for doc in docs:
                    if "user_id" not in doc.metadata:
                        doc.metadata["user_id"] = user_id
            return docs
        docs = []
        for i, text in enumerate(documents):
            metadata = metadata_list[i] if metadata_list else {}
            if user_id:
                metadata["user_id"] = user_id
            docs.append(Document(page_content=text, metadata=metadata))
        return docs

    def create_collection(
        self,
        documents: Union[List[str], List[Document]],
        collection_name: str,
        metadata_list: Optional[List[dict]] = None,
        mode: str = "overwrite",
        user_id: Optional[str] = None,
    ) -> Optional[PGVector]:
        if not documents:
            logger.error("Documents list cannot be empty.")
            return None
        if mode not in ["overwrite", "append"]:
            logger.error("Invalid mode. Must be 'overwrite' or 'append'.")
            return None

        final_collection_name = self._build_final_name(collection_name, user_id)
        docs = self._create_documents(documents, metadata_list, user_id)

        try:
            # Fixed: embeddings (plural)
            vectorstore = PGVector.from_documents(
                documents=docs,
                embedding=self.embeddings,
                connection=self.connection_string,
                collection_name=final_collection_name,
                use_jsonb=True,
                pre_delete_collection=(mode == "overwrite"),
            )
            logger.info(f"Created/updated '{final_collection_name}' in {mode} mode with {len(docs)} docs.")
            # Invalidate cache (if exists)
            final_name = self._build_final_name(collection_name, user_id)
            self._bm25_cache.pop(final_name, None)  # Safe del (no error if missing)
            return vectorstore
        except Exception as e:
            logger.error(f"Error creating collection: {e}")
            return None

    def load_collection(self, collection_name: str, user_id: Optional[str] = None) -> Optional[PGVector]:
        final_collection_name = self._build_final_name(collection_name, user_id)
        try:
            vectorstore = PGVector(
                connection=self.connection_string,
                embeddings=self.embeddings,  # Plural
                collection_name=final_collection_name,
                use_jsonb=True,
            )
            logger.info(f"Loaded '{final_collection_name}'")
            return vectorstore
        except Exception as e:
            logger.error(f"Error loading '{final_collection_name}': {e}")
            return None

    def add_documents(
        self,
        documents: Union[List[str], List[Document]],
        collection_name: str,
        metadata_list: Optional[List[dict]] = None,
        user_id: Optional[str] = None,
    ) -> Optional[List[str]]:
        if not documents:
            logger.error("Documents list cannot be empty.")
            return None

        vectorstore = self.load_collection(collection_name, user_id)
        if not vectorstore:
            logger.error(f"Failed to load '{collection_name}'")
            return None

        docs = self._create_documents(documents, metadata_list, user_id)
        final_name = self._build_final_name(collection_name, user_id)
        try:
            ids = vectorstore.add_documents(docs)
            logger.info(f"Added {len(docs)} docs to '{collection_name}'")
            # Invalidate cache (safe pop)
            self._bm25_cache.pop(final_name, None)
            return ids
        except Exception as e:
            logger.error(f"Error adding documents: {e}")
            return None

    def delete_collection(self, collection_name: str, user_id: Optional[str] = None) -> bool:
        vectorstore = self.load_collection(collection_name, user_id)
        if not vectorstore:
            logger.error(f"Failed to load '{collection_name}' for deletion")
            return False
        final_name = self._build_final_name(collection_name, user_id)
        try:
            vectorstore.delete_collection()
            logger.warning(f"Deleted '{final_name}'")
            # Invalidate cache
            self._bm25_cache.pop(final_name, None)
            return True
        except Exception as e:
            logger.error(f"Error deleting collection: {e}")
            return False

    def get_collection_summary(self) -> Dict[str, Any]:
        try:
            with self._engine.connect() as conn:
                result = conn.execute(text(f"SELECT COUNT(*) FROM {self.COLLECTION_TABLE}"))
                total = result.scalar()
                result = conn.execute(text(f"SELECT name FROM {self.COLLECTION_TABLE} ORDER BY name"))
                collections = [row[0] for row in result.fetchall()]
            summary = {"total_collections": total, "collections": collections}
            logger.info(f"DB has {total} collections.")
            return summary
        except Exception as e:
            logger.error(f"Error in summary: {e}")
            return {}


    def list_user_collections(self, user_id: str | None = None) -> Dict[str, Any]:
        try:
            with self._engine.connect() as conn:

                # CASE 1 → user_id provided → prefix filter
                if user_id:
                    prefix = f"{user_id}_"
                    count_query = text(
                        f"SELECT COUNT(*) FROM {self.COLLECTION_TABLE} WHERE name LIKE :prefix"
                    )
                    list_query = text(
                        f"SELECT name FROM {self.COLLECTION_TABLE} WHERE name LIKE :prefix ORDER BY name"
                    )
                    params = {"prefix": prefix + "%"}

                # CASE 2 → no user_id → return all collections
                else:
                    count_query = text(
                        f"SELECT COUNT(*) FROM {self.COLLECTION_TABLE}"
                    )
                    list_query = text(
                        f"SELECT name FROM {self.COLLECTION_TABLE} ORDER BY name"
                    )
                    params = {}

                # Execute both queries
                total = conn.execute(count_query, params).scalar()
                result = conn.execute(list_query, params)
                collections = [row[0] for row in result.fetchall()]

            summary = {
                "user_id": user_id,
                "total_collections": total,
                "collections": collections
            }

            logger.info(f"User '{user_id}' has {total} collections.")
            return summary

        except Exception as e:
            logger.error(f"Error listing for '{user_id}': {e}")
            return {}



    def load_docs_from_db(self, collection_name: str, user_id: Optional[str] = None) -> List[Document]:
        final_name = self._build_final_name(collection_name, user_id)
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    text(f"SELECT uuid FROM {self.COLLECTION_TABLE} WHERE name = :name"),
                    {"name": final_name}
                )
                collection_id_row = result.fetchone()
                if not collection_id_row:
                    logger.warning(f"No collection '{final_name}' found in DB")
                    return []

                collection_uuid = collection_id_row[0]
                result = conn.execute(
                    text(f"""
                        SELECT c.id, c.document, c.cmetadata
                        FROM {self.EMBEDDINGS_TABLE} c
                        WHERE c.collection_id = :collection_id
                        ORDER BY c.id
                    """),
                    {"collection_id": str(collection_uuid)}
                )
                rows = result.fetchall()

                docs = []
                for row in rows:
                    try:
                        cmeta = row[2]
                        if cmeta is None:
                            metadata = {}
                        elif isinstance(cmeta, str):
                            metadata = json.loads(cmeta) if cmeta else {}
                        else:  # Already dict
                            metadata = cmeta if isinstance(cmeta, dict) else {}
                        
                        doc = Document(
                            page_content=row[1] or "",
                            metadata=metadata
                        )
                        docs.append(doc)
                    except (json.JSONDecodeError, TypeError) as e:
                        logger.warning(f"Invalid cmetadata for doc {row[0]}: {e} (using empty metadata)")
                        doc = Document(
                            page_content=row[1] or "",
                            metadata={}
                        )
                        docs.append(doc)

            logger.info(f"Loaded {len(docs)} Documents from DB for BM25 in '{final_name}'")
            return docs
        except Exception as e:
            logger.error(f"Error fetching docs from DB for '{final_name}': {e}")
            return []

    def get_retriever(
        self,
        collection_name: str,
        user_id: Optional[str] = None,
        top_k = int(os.getenv("VECTOR_K", 2))
    ) -> EnsembleRetriever:
        
        bm25_k = int(os.getenv("BM25_K", 2))
        ef = int(os.getenv("EF", 10))
        bm25_weight = float(os.getenv("BM25_WEIGHT", 0.3))
        similarity_weight = float(os.getenv("SIMILARITY_WEIGHT", 0.3))
        mmr_weight = float(os.getenv("MMR_WEIGHT", 0.4))

        vectorstore = self.load_collection(collection_name, user_id)
        if not vectorstore:
            raise ValueError(f"Failed to load collection '{collection_name}'")

        search_kwargs = {"k": top_k, "ef": ef}
        retriever1 = vectorstore.as_retriever(search_type="similarity", search_kwargs=search_kwargs)
        retriever2 = vectorstore.as_retriever(
            search_type="mmr", search_kwargs={**search_kwargs, "lambda_mult": 0.5}
        )

        final_name = self._build_final_name(collection_name, user_id)
        # Debug print (remove in prod)
        print(f'Cache before check: {self._bm25_cache}')
        
        if final_name not in self._bm25_cache:
            docs = self.load_docs_from_db(collection_name, user_id)
            if docs:
                bm25 = BM25Retriever.from_documents(docs)
                bm25.k = bm25_k
                self._bm25_cache[final_name] = bm25
                logger.info(f"Initialized fresh DB-based BM25 for '{final_name}' with {len(docs)} docs")
            else:
                self._bm25_cache[final_name] = None
                logger.warning(f"No docs for BM25 in '{final_name}' (empty collection)")
        else:
            logger.info(f"Using cached BM25 for '{final_name}'")

        bm25_retriever = self._bm25_cache.get(final_name)
        # Fixed: Removed bm25_retriever = None (was forcing no BM25)
        if bm25_retriever:
            print('Using full hybrid (with BM25)')  # Debug: Confirms BM25 use
            return EnsembleRetriever(
                retrievers=[bm25_retriever, retriever1, retriever2],
                weights=[bm25_weight, similarity_weight, mmr_weight]
            )
        else:
            print('\nFallback: Vector-only (no BM25)\n')  # Debug
            norm_sim = similarity_weight / (similarity_weight + mmr_weight)
            norm_mmr = mmr_weight / (similarity_weight + mmr_weight)
            return EnsembleRetriever(retrievers=[retriever1, retriever2], weights=[norm_sim, norm_mmr])

    def query(
        self,
        query: str,
        collection_name: str,
        top_k: int = 5,
        user_id: Optional[str] = None,
        **retriever_kwargs
    ) -> Optional[List[Document]]:
        try:
            retriever = self.get_retriever(collection_name, user_id, **retriever_kwargs)
            results = retriever.invoke(query)[:top_k]
            final_name = self._build_final_name(collection_name, user_id)
            logger.info(f"DB-hybrid retrieved {len(results)} results for '{query[:50]}...' from '{final_name}'")
            return results
        except Exception as e:
            logger.error(f"Error in DB-hybrid query: {e}")
            return None

