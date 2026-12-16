import os
from uuid import uuid5, NAMESPACE_URL
import httpx
from qdrant_client import QdrantClient, models
from app import storage
from app.steps import docs_contract

def run():
    docs_contract.run()
    docs = storage.read("silver/documents").to_pylist()
    client = QdrantClient(url="http://qdrant:6333",api_key=os.environ["QDRANT_API_KEY"],timeout=120,check_compatibility=False)
    if not client.collection_exists("docs"):
        client.create_collection("docs",vectors_config=models.VectorParams(size=384,distance=models.Distance.COSINE))
    for name in ("doc_id","category","min_role"):
        client.create_payload_index("docs",name,field_schema=models.PayloadSchemaType.KEYWORD,wait=True)
    ids = []
    with httpx.Client(timeout=120) as http:
        for start in range(0,len(docs),16):
            batch = docs[start:start+16]
            response = http.post("http://litellm:4000/v1/embeddings",headers={"Authorization":"Bearer "+os.environ["VK_PIPELINE"]},
                json={"model":"embed","input":[d["title"]+". "+d["content"] for d in batch]})
            response.raise_for_status()
            vectors = sorted(response.json()["data"],key=lambda item:item["index"])
            assert len(vectors)==len(batch)
            points=[]
            for doc, vector in zip(batch,vectors):
                assert len(vector["embedding"])==384
                point_id = str(uuid5(NAMESPACE_URL,doc["doc_id"]))
                ids.append(point_id)
                points.append(models.PointStruct(id=point_id,vector=vector["embedding"],payload=doc))
            client.upsert("docs",points=points,wait=True)
    client.delete("docs",points_selector=models.FilterSelector(filter=models.Filter(must_not=[models.HasIdCondition(has_id=ids)])),wait=True)
    return {"changed":True,"rows":len(ids)}
