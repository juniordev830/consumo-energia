# Consumo de Energia

MVP em **C# / .NET 8** para estimar o consumo mensal por aparelho e comparar o custo total.

**Navegação** · [Funcionalidades](#funcionalidades) · [Executar](#executar) · [Cenários de uso](#comparar-dois-cenários) · [Guia do código](docs/ENGENHARIA_REVERSA.md)

## Funcionalidades

- Recebe um cenario JSON com tarifa informada pelo usuario, potencia em watts, horas por dia e dias de uso.
- Calcula kWh = W / 1000 × horas/dia × dias para cada aparelho.
- Calcula custo em reais a partir dos valores decimais recebidos, com um único arredondamento monetário por aparelho e total como soma desses valores.
- Valida dados negativos, dias fora de 1 a 31, horas acima de 24, nomes vazios, duplicados e com controles proibidos.
- Gera relatorio JSON, sem banco de dados, contas, coleta de dados ou consulta a tarifas externas.

## Limites de entrada

Os campos `tarifaPorKwh` e `aparelhos` são obrigatórios. Cada aparelho precisa de `nome`, `watts`, `horasPorDia` e `dias`. Tarifa gratuita ou aparelho sem uso são representados com zero explícito em `tarifaPorKwh` ou `horasPorDia`; omitir um campo não equivale a zero.

Tarifa (0 a 1000 R$/kWh), potência (acima de zero até 1.000.000 W) e
horas (0 a 24 por dia) são verificadas antes do arredondamento para
`decimal`, inclusive em notação exponencial JSON. Uma fração além
do limite não é aceita mesmo quando arredondaria para o máximo;
valores negativos não nulos também não são aceitos como zero.

Cada cenário deve ser um arquivo JSON regular com no máximo **1 MB**
(1.000.000 bytes). O programa verifica o tamanho antes de ler o conteúdo
e rejeita arquivos maiores. Links simbólicos e pontos de nova análise no
arquivo ou nas pastas do caminho são recusados. Antes de normalizar um
caminho com `..`, a CLI verifica seus componentes intermediários originais,
recusando links, arquivos comuns e diretórios inexistentes. A navegação por
diretórios existentes continua permitida.
No Linux, uma consulta `statx` (kernel 4.11+, libc com suporte) exige arquivo
regular antes da abertura: FIFOs, sockets e dispositivos são recusados.
Se não for possível verificar o tipo, a leitura falha. Em outros sistemas,
a proteção contra objetos especiais não foi validada.
Use diretórios confiáveis e arquivos comuns: essa inspeção não protege contra
troca concorrente do caminho ou objetos especiais do sistema. Os documentos devem usar **UTF-8 válido**: bytes
inválidos são rejeitados sem reproduzir os bytes ou a posição no diagnóstico,
evitando substituir silenciosamente caracteres em
nomes dos aparelhos. O BOM UTF-8 é aceito, mas arquivos UTF-16/UTF-32 não são
interpretados como JSON UTF-8. Nomes de campos com escapes Unicode incompletos são rejeitados com diagnóstico. Esse limite também se aplica aos dois cenários
passados no modo de comparação.

Nomes com o mesmo acento escrito em formas Unicode equivalentes identificam
o mesmo aparelho na validação, na comparação e na simulação. Acentos não
são removidos: `Lâmpada` e `Lampada` continuam distintos. O relatório
preserva a grafia informada.

<!-- mapa-arquitetura: referencia-2026-12-17 -->
## Arquitetura e fluxo dos dados

```mermaid
flowchart TD
    subgraph MAPA["Fluxo do projeto"]
        subgraph entry["ENTRADA"]
            files("Um ou dois cenários<br/>JSON local")
            read("Caminho original e normalizado, leitura e validação literal<br/>Program.cs")
            files -->|"fornece cenários"| read
        end
        subgraph domain["CÁLCULO E PLANEJAMENTO"]
            estimate("Validação de nomes e estimativa de kWh<br/>Program.cs")
            exact("Custo exato antes do centavo e minutos inteiros<br/>CalculoExato.cs")
            estimate -->|"calcula e arredonda uma vez"| exact
            analysis("Comparação, orçamento e simulação de horas, dias (um, todos ou série de períodos) e tarifa<br/>ComparadorCenarios.cs e módulos afins")
        end
        subgraph package["PACOTE DE FONTES INTERNO"]
            allowlist("Fontes autorizadas<br/>scripts/package_candidate.py")
            bundle("ZIP e manifesto SHA-256")
            allowlist -->|"confere o conjunto e limita leitura"| staged("ZIP temporário privado, CRC e fsync")
            staged -->|"publicação exclusiva"| bundle
        end
        subgraph outputs["SAÍDAS DA CLI"]
            quiet("Validação bem-sucedida<br/>código 0, sem relatório")
            report("Resultado<br/>relatório JSON detalhado ou agregado<br/>inclusive cenário único")
            error("Diagnóstico na saída de erro<br/>código 2")
        end
        read -->|"passa dados válidos"| estimate
        estimate -->|"fornece estimativas"| analysis
        estimate -->|"confirma --validate"| quiet
        estimate -->|"informa consumo e custo"| report
        analysis -->|"apresenta análise"| report
        read -.->|"entrada inválida"| error
        estimate -.->|"cenário inválido"| error
    end
    classDef blue fill:#f0f4ff,stroke:#5975a2,color:#17243b
    classDef green fill:#effbf4,stroke:#537b66,color:#17243b
    classDef peach fill:#fff6eb,stroke:#95664c,color:#17243b
    class files,read,allowlist,bundle blue
    class estimate,exact,analysis green
    class quiet,report,error peach
    style entry fill:#dce7fa,stroke:#5975a2,color:#17243b,rx:12px,ry:12px
    style domain fill:#dceee5,stroke:#537b66,color:#17243b,rx:12px,ry:12px
    style outputs fill:#f5e6d9,stroke:#95664c,color:#17243b,rx:12px,ry:12px
    style MAPA fill:#e4e8fb,stroke:#9b8cba,color:#232642
```

A [CLI](src/ConsumoEnergia/Program.cs) lê um cenário local (dois em `--compare`), valida a estrutura do JSON e usa o estimador para validar os valores e calcular kWh e custo. `--validate` executa essas verificações sem imprimir relatório; o processamento de entradas inválidas termina com código 2.

Nomes de aparelhos e seletores de simulação/limite rejeitam caracteres de
controle, controles bidirecionais e separadores Unicode U+2028/U+2029 antes
de ajustar espaços; acentos, nomes válidos e caracteres de junção como ZWJ
em emojis permanecem aceitos. Cada nome exige pelo menos uma letra, número,
símbolo ou sinal de pontuação: somente espaços, caracteres de formato ou
marcas combinantes isoladas não formam um identificador. UTF-16 malformado
também é recusado pela biblioteca. Não há relatório parcial ao rejeitar o nome,
inclusive no modo agregado. O diagnóstico não repete a entrada e o arquivo
original permanece intacto. Esses controles reduzem confusão visual no
consumidor de JSON, sem constituir anonimização ou filtro geral de texto.

O [cálculo monetário](src/ConsumoEnergia/CalculoExato.cs) usa a representação
inteira e a escala dos valores `decimal` já decodificados, calcula a fração
do custo e arredonda diretamente para centavos (pontos médios afastados de
zero). Não arredonda um valor intermediário de kWh para então obter o custo.
Os kWh exibidos continuam limitados à precisão de `decimal`; nos casos
extremos, recalcular a partir do kWh exibido pode produzir centavos diferentes.

A [comparação](src/ConsumoEnergia/ComparadorCenarios.cs), a [análise do orçamento](src/ConsumoEnergia/AnaliseOrcamento.cs), a [simulação de horas](src/ConsumoEnergia/SimuladorHoras.cs) e o [limite de uso](src/ConsumoEnergia/LimiteUso.cs) usam a mesma base de cálculo. A simulação de tarifa compara estimativas com tarifas diferentes; nenhum modo altera os arquivos de entrada. Para detalhes dos módulos, consulte o [guia do código](docs/ENGENHARIA_REVERSA.md).

## Executar

Instale o SDK .NET 8 e execute na raiz:

```bash
dotnet run --project src/ConsumoEnergia -- examples/cenario.json
dotnet run --project src/ConsumoEnergia -- --self-test
```

O primeiro comando imprime um relatório JSON com `totalKwh` de **25,50 kWh**
e `custoTotal` de **R$ 20,40**, usando a tarifa fictícia de R$ 0,80/kWh.
A lâmpada representa 1,50 kWh (R$ 1,20) e o ventilador, 24 kWh (R$ 19,20).
No JSON, os decimais usam ponto. O segundo comando deve imprimir
`Testes internos OK`. Nenhum dos comandos altera o cenário.

Para compartilhar somente os totais de um cenário, sem a tarifa ou os nomes
e os valores individuais, use:

```bash
dotnet run --project src/ConsumoEnergia -- examples/cenario.json --somente-totais
```

O JSON contém exclusivamente `totalKwh` e `custoTotal`. A validação integral
do cenário continua obrigatória e o arquivo não é alterado. O comando sem
a opção preserva o relatório detalhado original. Os totais ainda podem
revelar informações sobre uso e custos: revise antes de compartilhar.

## Validar sem gerar relatório

Use a mesma validação do cálculo antes de processar um cenário em um script:

```bash
dotnet build src/ConsumoEnergia --configuration Release
dotnet src/ConsumoEnergia/bin/Release/net8.0/ConsumoEnergia.dll --validate examples/cenario.json
```

O exemplo termina com código **0** e sem saída da CLI. Um cenário inválido
retorna **2** e escreve o motivo na saída de erros. O comando não altera o
arquivo nem imprime relatório de consumo; trate os diagnósticos de cenários
reais como privados, pois podem citar campos ou aparelhos.

## CI e limites

O [workflow de CI](.github/workflows/ci.yml) compila em Release, executa
`--self-test` e roda exemplos de relatório, comparação e orçamento.
Para repetir as verificações da CLI de comparação e de tarifa, use
Python 3 e execute na raiz do clone:

```bash
dotnet build src/ConsumoEnergia --configuration Release
python3 tests/test_comparacao_entrada.py dotnet src/ConsumoEnergia/bin/Release/net8.0/ConsumoEnergia.dll
python3 tests/test_simulacao_de_tarifa.py dotnet src/ConsumoEnergia/bin/Release/net8.0/ConsumoEnergia.dll
```

Estimativas nao consideram impostos, bandeiras tarifarias, potencia variavel ou tarifas escalonadas. Valores sao aproximados e dependem dos dados informados.

Proximas etapas: persistencia local, interface acessivel e avaliacao de Blazor.


## Comparar dois cenários

O comparador recebe **dois arquivos JSON** e mostra o consumo e custo anterior, o novo valor e a diferença para cada aparelho (inclusive quando existe em apenas um cenário).

```bash
dotnet run --project src/ConsumoEnergia -- --compare examples/cenario.json examples/cenario-economico.json
```

Nos arquivos de exemplo, o consumo cai de 25,50 para 18,30 kWh e o custo
de R$ 20,40 para R$ 14,64. Os campos `diferencaTotalKwh` e
`diferencaTotalCusto` mostram `-7.20` e `-5.76`, respectivamente.

**Diferença = novo − anterior**. Portanto, valores negativos representam redução de consumo ou despesa. O custo depende da tarifa informada em cada cenário; é possível testar a troca de tarifa e o tempo de utilização sem alterar dados anteriores. Resultados são estimativas, não uma promessa de economia na conta real.

Em comparações longas, use `--somente-alterados` no fim do comando
para manter em `porAparelho` apenas linhas com diferença de kWh ou de
custo em reais. Os dois relatórios completos e os totais continuam na saída.
Um aparelho sem consumo nem custo não aparece nessa lista só por ter sido
incluído ou removido.

```bash
dotnet run --project src/ConsumoEnergia -- --compare examples/cenario.json examples/cenario-economico.json --somente-alterados
```

Para compartilhar só consumo e custo totais de cada cenário e suas diferenças,
use `--compare ANTES.json DEPOIS.json --somente-totais`. O relatório não inclui
nomes de aparelhos, suas linhas individuais nem o campo de tarifa. As opções
`--somente-totais` e `--somente-alterados` não se combinam.

## Planejar um limite de gastos mensais

Uma análise opcional compara a estimativa de consumo com um **orçamento mensal em reais** fornecido por você e mostra saldo previsto, percentual utilizado e os três aparelhos com maior custo estimado.

```bash
dotnet run --project src/ConsumoEnergia -- --budget examples/cenario.json 100.00
```

Para compartilhar só o resultado agregado, acrescente `--somente-totais`:
o JSON mantém limite, custo, saldo, indicador de ultrapassagem e percentual,
mas omite `maioresCustos` (nomes e valores por aparelho). Sem a opção,
o ranking continua disponível.

Use ponto para separar os centavos (ex.: `100.00`). O limite deve ficar entre R$ 0,01 e R$ 1.000.000,00. Saldo negativo indica ultrapassagem da meta. O ranking serve para revisão dos dados de consumo e **não** recomenda desligar equipamentos essenciais. O programa não acessa contas de energia, não altera tarifas e não promete redução real dos custos.

## Simular mudanças de horas por dia

O modo `--simulate` permite alterar **apenas na simulação** o número de horas diárias de um aparelho do cenário, sem editar o arquivo original. O cálculo reutiliza o estimador e comparador de cenários e apresenta as diferenças em consumo de kWh e reais.

```bash
dotnet run --project src/ConsumoEnergia -- --simulate examples/cenario.json "Lampada LED" 2.5
dotnet run --project src/ConsumoEnergia -- --simulate examples/cenario.json "Lampada LED" 2:30
```

O nome do aparelho aceita diferenças entre maiúsculas e minúsculas; as novas horas devem ficar entre **0 e 24**. Use ponto para horas decimais ou `H:MM` para horas e minutos. Em `H:MM`, use dois dígitos para os minutos; o limite é `24:00`. Minutos inteiros que
não formam uma fração decimal exata de hora (como `0:01`) permanecem exatos
no cálculo; o campo `horasSimuladas` exibe a aproximação decimal. Tempos como
`2:30` e `2.5` continuam equivalentes. Uma diferença negativa de custo indica redução estimada, não economia garantida na conta real. Os testes internos abrangem redução, simulação sem alteração, aparelho inexistente e horas inválidas.

Para compartilhar apenas totais antes e depois e suas diferenças, acrescente
`--somente-totais`. A saída tem a mesma estrutura agregada do comparador: não
contém nome do aparelho, linhas individuais, horas originais/simuladas ou tarifa.
Os cálculos e validações continuam iguais; revise os totais antes de compartilhar,
pois valores agregados também podem ser sensíveis.

## Documentação de desenvolvimento

O [guia de validação e evolução](docs/GUIA_DE_VALIDACAO.md) reúne os comandos de verificação e os próximos incrementos. O [guia do código](docs/ENGENHARIA_REVERSA.md) explica os contratos da CLI, os modelos e um roteiro de estudo.

Mantido por [João Junior](https://github.com/juniordev830).


## Encontrar um limite de uso

`--budget-usage` estima o maior tempo diário, em minutos inteiros, de
um aparelho sem aumentar suas horas atuais e sem alterar o uso dos outros.
O resultado usa a tarifa e os custos do próprio cenário. O maior minuto
admissível é encontrado sem antecipar arredondamentos de horas ou de centavos;
o limite superior é a parte inteira dos minutos correspondentes às horas
decimais originalmente informadas.

```bash
dotnet run --project src/ConsumoEnergia -- --budget-usage examples/cenario.json "Ventilador" 10.00
```

Substitua o nome e o orçamento pelos seus valores. Os dois modos de orçamento aceitam reais com ponto decimal e exigem centavos inteiros (por exemplo, `50.00`; `50.001` é inválido). Se os demais aparelhos
já ultrapassarem o orçamento, `viavel` será falso e não haverá sugestão em
minutos. `0` minutos, por outro lado, é uma solução matemática possível.
Não é uma conta da distribuidora nem instrução para desligar aparelhos.
Veja a [especificação](docs/specs/001-uso-no-orcamento.md).

## Simular dias de uso em um período

Use a CLI para estimar, por exemplo, o efeito de utilizar um aparelho em 15 dias
em vez de todos os dias do período, sem modificar o JSON original:

```sh
dotnet run --project src/ConsumoEnergia -- --simulate-days examples/cenario.json "Lampada LED" 15
dotnet run --project src/ConsumoEnergia -- --simulate-days examples/cenario.json "Lampada LED" 15 --somente-totais
```

O número precisa ser inteiro entre 1 e 31, como no cenário original. A seleção
é normalizada e não diferencia maiúsculas de minúsculas. Tarifa, potência,
horas diárias e todos os demais aparelhos são preservados, e a saída usa a
mesma metodologia de comparação: novo menos anterior. Com
`--somente-totais`, apenas os totais e diferenças agregados são exibidos, sem
nome, dias ou tarifa. Cenário inválido, aparelho ausente ou quantidade fora dos
limites retornam código 2 sem relatório. Para simular desligamento completo,
use o modo de horas com zero horas.

## Simular dias de uso em todos os aparelhos

Para testar um número comum de dias de uso em **todos** os aparelhos,
sem mudar potência, horas diárias, tarifa ou arquivo original:

```bash
dotnet run --project src/ConsumoEnergia -- --simulate-all-days examples/cenario.json 28 --somente-totais
```

O intervalo vai de 1 a 31 dias. O resultado usa o mesmo formato de
`--compare`; opcionalmente filtre linhas alteradas com `--somente-alterados`
ou use somente os totais, sem nomes e tarifa. A hipótese substitui os
dias de cada aparelho, não representa automaticamente o período real da
fatura nem recomenda uma alteração elétrica.

### Série de alternativas

```bash
dotnet run --project src/ConsumoEnergia -- --days-series examples/cenario.json 28 31
```

Gera uma lista JSON ordenada de pontos `dias`, `totalKwh` e `custoTotal`
para cada número de dias entre os limites inclusivos (1–31). Cada ponto
recalcula o custo por aparelho, sem multiplicar valores já arredondados.
A entrada inteira é validada e preservada; nenhuma identificação de aparelho
ou tarifa aparece na saída. São hipóteses independentes, não uma série
histórica, previsão de fatura nem orientação de segurança elétrica.

## Simular uma mudança de tarifa

Use `--simulate-tariff` para testar uma tarifa hipotética sem copiar ou
editar o cenário. A saída segue o formato de `--compare`. Consumo, aparelhos
e tempo de uso não mudam; a comparação mostra apenas a diferença estimada
nos custos.

```bash
dotnet run --project src/ConsumoEnergia -- --simulate-tariff examples/cenario.json 0.95
dotnet run --project src/ConsumoEnergia -- --simulate-tariff examples/cenario.json 0.95 --somente-alterados
```

O filtro opcional mantém em `porAparelho` só os aparelhos cujo custo
estimado mudou em centavos. Se nenhum mudar, a lista fica vazia. Os totais
e os relatórios completos `anterior` e `novo` continuam iguais aos da
simulação sem filtro.

A alternativa `--somente-totais` mantém apenas totais de kWh/custo antes e
depois, e suas diferenças, no mesmo formato de `--compare --somente-totais`.
Não imprime tarifas ou dados individuais, nem modifica o cenário. Não combine
essa opção com `--somente-alterados`.

Informe de 0 a 1000 R$/kWh, com ponto decimal. O programa não busca tarifas
nem calcula o valor real de uma conta de energia.

## Candidato interno versionado

Antes de gerar o ZIP, a ferramenta recusa fontes com múltiplos links físicos,
links simbólicos, mudanças detectáveis durante a leitura e membros acima de
2 MiB, inclusive se crescerem durante a coleta. A proteção não constitui
um snapshot atômico: mantenha o checkout e o destino confiáveis. A ferramenta
reconfere todo o conjunto antes da publicação, valida o ZIP temporário e
publica exclusivamente por link físico, sem sobrescrever o destino. O sistema
de arquivos do destino precisa suportar links físicos.

Consulte o [guia do candidato 0.1.1](docs/CANDIDATO.md) para construir o ZIP de fontes, validar a CLI extraída, medir desempenho e reverter. Diagnósticos não reproduzem nomes duplicados, chaves privadas nem caminhos de falhas de acesso. A licença autoral permanece pendente; não é distribuição comercial autorizada.
