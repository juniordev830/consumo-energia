# Horas e minutos no modo de simulação

Quem conhece o tempo diário em horas e minutos pode informar a duração sem converter manualmente para horas decimais.

## Critérios de aceitação

- `--simulate CENARIO APARELHO H:MM` aceita uma ou duas casas nas horas e exatamente duas nos minutos. `2:30` tem a mesma saída de `2.5`.
- `0:00` e `24:00` são válidos. Minutos fora de 00–59, duração acima de 24 horas ou formato incompleto são rejeitados com código 2, mensagem em stderr e nenhuma saída JSON.
- O formato decimal com ponto continua válido. A opção `H:MM` não altera
  os arquivos do cenário nem a tarifa fornecida. Minutos que não podem ser
  representados exatamente como horas em decimal não são aproximados no
  cálculo; `horasSimuladas` apresenta sua representação decimal. O custo
  arredonda uma única vez para centavos, com pontos médios afastados de zero,
  como nos demais modos.

- `--simulate CENARIO.json APARELHO HORAS --somente-totais` retorna somente a comparação agregada antes/depois, sem nome do aparelho, horas ou tarifa; valida a mesma entrada e preserva o arquivo.
