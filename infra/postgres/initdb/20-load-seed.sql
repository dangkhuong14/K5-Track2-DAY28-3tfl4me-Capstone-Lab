COPY crm.accounts FROM '/seed/accounts.csv' WITH (FORMAT csv, HEADER true);
COPY erp.orders FROM '/seed/orders.csv' WITH (FORMAT csv, HEADER true);
COPY erp.credit_requests FROM '/seed/credit_requests.csv' WITH (FORMAT csv, HEADER true);
