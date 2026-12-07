-- Uma linha por reunião e comissão, como na agenda oficial. Reunião conjunta aparece para cada
-- colegiado. Os links levam aos documentos oficiais (pauta, resultado, ata, e-Cidadania).
select *, current_timestamp as materializado_em
from {{ ref('stg_reunioes_comissao') }}
