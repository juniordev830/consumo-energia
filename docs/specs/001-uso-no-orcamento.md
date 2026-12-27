# 001: uso de um aparelho sob um orçamento

Determinar, com a tarifa e os dados já informados, quantos minutos
inteiros por dia um aparelho pode operar sem ultrapassar o orçamento.
Os demais aparelhos permanecem iguais. É uma estimativa, não uma
orientação para ligar ou desligar equipamentos.

## Aceitação

- Não aumenta as horas atuais; o resultado é o maior número de minutos
  inteiros que cabe no orçamento, usando os mesmos centavos do estimador.
  A parte inteira do tempo originalmente informado é calculada sem aproximar
  primeiro a multiplicação das horas por 60; o custo para cada candidato a
  limite mantém os minutos exatos até o arredondamento monetário.
- Se os demais aparelhos já excedem o limite, devolve inviável com o
  custo restante. Se o orçamento cabe somente sem uso do aparelho,
  devolve zero minutos como solução possível.
- Rejeita aparelho desconhecido e orçamento inválido. Não altera o
  cenário, não busca tarifas externas e não altera os comandos existentes.
- Validar no domínio e executar o comando real com arquivos fictícios.
