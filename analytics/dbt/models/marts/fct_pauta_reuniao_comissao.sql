-- Uma linha por item de pauta; audiência pública sem itens fica com item_ordem 0 e a finalidade.
select *, current_timestamp as materializado_em
from {{ ref('stg_pauta_reuniao_comissao') }}
