import duckdb
from app import storage
from app.steps import contract

def run():
    contract.run(write_artifacts=False)
    with duckdb.connect() as con:
        for name in ("accounts", "orders", "credit_requests"):
            con.register(name, storage.read("silver/" + name))
        facts = con.execute("""SELECT a.id account_id,a.display_name AS "name",a.segment,a.region,a.credit_vnd,
            coalesce(o.n,0)::BIGINT confirmed_orders,coalesce(o.total,0)::BIGINT confirmed_total_vnd,
            coalesce(r.n,0)::BIGINT open_requests FROM accounts a
            LEFT JOIN (SELECT account_id,count(*) n,sum(amount_vnd) total FROM orders
              WHERE status IN ('confirmed','paid') GROUP BY account_id) o ON a.id=o.account_id
            LEFT JOIN (SELECT account_id,count(*) n FROM credit_requests
              WHERE status='submitted' GROUP BY account_id) r ON a.id=r.account_id""").fetch_arrow_table()
        con.register("facts", facts)
        regions = con.execute("""SELECT region,count(*)::BIGINT accounts,sum(credit_vnd)::BIGINT credit_vnd,
            sum(confirmed_orders)::BIGINT confirmed_orders,sum(confirmed_total_vnd)::BIGINT confirmed_total_vnd,
            sum(open_requests)::BIGINT open_requests FROM facts GROUP BY region ORDER BY region""").fetch_arrow_table()
    storage.write("gold/account_facts", facts)
    storage.write("gold/region_summary", regions)
    storage.artifact("manifests/gold-source.json", {n:storage.delta("silver/"+n).version() for n in ("accounts","orders","credit_requests")})
    return {"changed": True, "rows": facts.num_rows, "tables": {"account_facts": facts.num_rows, "region_summary": regions.num_rows}}
