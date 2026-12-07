select reuniao_id, comissao_id, sigla_comissao, nome_comissao, data_inicio, titulo, tipo, situacao,
       realizada, local, url_pauta, url_resultado, url_ata, url_ecidadania, timestamp_ingestao
from {{ source('oltp', 'reunioes_comissao') }}
