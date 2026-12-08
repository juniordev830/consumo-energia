# Diagnóstico dos arquivos comparados

Ao comparar dois arquivos, uma falha de leitura ou validação do cenário
deve indicar se é do cenário anterior ou do novo, preservando a razão.
O comando termina com status 2, sem JSON parcial e sem modificar arquivos.
Após corrigir a origem indicada, a comparação retorna o mesmo formato
e os mesmos cálculos de antes.
