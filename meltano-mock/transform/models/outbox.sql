{{ config(materialized='external', location=env_var('OUTBOX_PATH') ~ 'customers_by_domain.csv') }}
select * from {{ ref('customers_by_domain') }}
