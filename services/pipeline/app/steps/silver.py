import duckdb
from app import storage

COLUMNS = {
    "accounts": {"id": "VARCHAR", "display_name": "VARCHAR", "region": "VARCHAR", "segment": "VARCHAR", "status": "VARCHAR", "credit_vnd": "BIGINT", "updated_at": "TIMESTAMPTZ"},
    "orders": {"id": "VARCHAR", "account_id": "VARCHAR", "amount_vnd": "BIGINT", "status": "VARCHAR", "updated_at": "TIMESTAMPTZ"},
    "credit_requests": {"id": "VARCHAR", "account_id": "VARCHAR", "requested_vnd": "BIGINT", "reason": "VARCHAR", "status": "VARCHAR", "idempotency_key": "VARCHAR", "updated_at": "TIMESTAMPTZ"},
}

def run():
    counts = {}
    with duckdb.connect() as con:
        con.register("bronze", storage.read("bronze/cdc"))
        for name, columns in COLUMNS.items():
            topic = ("vin.crm." if name == "accounts" else "vin.erp.") + name
            fields = ", ".join(f"CAST(json_extract_string(after_json, '$.{key}') AS {kind}) AS {key}" for key, kind in columns.items())
            table = con.execute(f"SELECT {fields} FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY topic, key_id ORDER BY offset_id DESC) rn FROM bronze WHERE topic=?) WHERE rn=1 AND op NOT IN ('d','t','x') AND after_json IS NOT NULL", [topic]).fetch_arrow_table()
            storage.write("silver/" + name, table)
            counts[name] = table.num_rows
    return {"changed": True, "rows": sum(counts.values()), "tables": counts}
