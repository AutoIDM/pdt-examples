select split_part(email, '@', 2) as domain, count(*) as customers
from {{ source('tap_mock', 'customers') }}
group by 1
