# Simular uma mudança de tarifa

- `--simulate-tariff CENARIO.json TARIFA_POR_KWH` usa os mesmos aparelhos, horas e dias para comparar a estimativa original com uma tarifa hipotética. Não altera o arquivo nem busca uma tarifa.
- A entrada usa ponto decimal, sem separador de milhar nem notação científica, e segue o intervalo inclusivo de 0 a 1000 R$/kWh do cenário.
- A saída usa o contrato de `--compare`: kWh não muda, e os custos e suas diferenças usam o mesmo arredondamento por aparelho. Tarifa igual à original tem diferença zero; tarifa zero é válida.
- Tarifa inválida produz código 2, diagnóstico em stderr e nenhum JSON em stdout. Os modos existentes não mudam. Apenas estimativa local, não cotação ou conta real.

- `--somente-totais` usa a mesma saída agregada de `--compare --somente-totais`, sem tarifas, nomes ou linhas individuais. É incompatível com `--somente-alterados`.
