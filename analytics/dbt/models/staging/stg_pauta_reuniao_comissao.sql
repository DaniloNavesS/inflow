select reuniao_id, parte_ordem, item_ordem, parte, deliberativa, finalidade, item, resultado,
       timestamp_ingestao
from {{ source('oltp', 'pauta_reuniao_comissao') }}
