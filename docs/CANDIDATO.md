# Candidato interno 0.1.1

Estimador local .NET 8, sem dependências externas ao runtime. O ZIP contém
somente fontes, documentação e exemplos fictícios; não inclui runtime,
binários, dados privados nem credenciais. Não há licença autoral declarada:
o candidato serve para validação interna, não autoriza redistribuição.

Na raiz do clone, com Python 3 e SDK .NET 8 instalados:

```sh
python3 scripts/package_candidate.py /tmp/consumo-candidato.zip
python3 scripts/test_candidate.py
dotnet build src/ConsumoEnergia -c Release
python3 scripts/benchmark.py dotnet src/ConsumoEnergia/bin/Release/net8.0/ConsumoEnergia.dll
```

O destino deve ser novo e estar em um sistema de arquivos com suporte a links físicos.
O ZIP é montado em arquivo temporário privado, validado (lista e CRC),
sincronizado e publicado exclusivamente por link físico; em falha o temporário
é removido e um destino existente não é sobrescrito. O manifesto lista hashes SHA-256 e a construção
normaliza ordem/atributos. O teste compara dois ZIPs, extrai e compila com
fontes NuGet vazias, roda a CLI real, repete as regressões de comparação/tarifa
na versão extraída e verifica o cenário intacto.
O benchmark mede inicialização do processo, leitura, cálculo e JSON para
10, 100 e 500 aparelhos, cinco amostras após um aquecimento, sem garantir SLA.

Para reverter, preserve os JSONs e compile a revisão anterior. Não há migração
de dados nem alteração de arquivos de entrada. Use somente arquivos JSON comuns
em diretórios confiáveis; não há isolamento contra objetos especiais ou
diretórios hostis. O programa rejeita links simbólicos e pontos de nova análise
nos componentes do caminho, mas a inspeção não é atômica com a abertura.
Diagnósticos de erro omitem nomes/valores duplicados, chaves de JSON, caminhos
do sistema e bytes inválidos UTF-8. Relatórios detalhados contêm nomes: proteja
os arquivos e revise antes de compartilhar.

O cálculo usa a tarifa informada e não valida a conta real, tributos,
bandeiras, demanda contratada ou medições da distribuidora.

A coleta exige arquivos regulares sem links simbólicos ou múltiplos links
físicos; valida identidade/metadados do caminho e do descritor antes e
depois da leitura. Cada membro pode ter até 2 MiB, tanto no tamanho inicial
quanto nos bytes lidos. Alterações detectadas interrompem a criação do ZIP. A identidade do conjunto
inteiro é conferida antes da montagem e novamente antes da publicação.
Use checkout e destino confiáveis: não é um snapshot atômico. Os testes do
pacote exercitam links físicos, troca/crescimento durante a coleta e os limites
de tamanho com fontes fictícias, além de interrupção da escrita, mudanças durante
a montagem, preservação do destino e reconstrução após extrair.
Sem SDK .NET, execute `python3 scripts/test_candidate.py --package-only`
para verificar apenas o pacote; essa opção não substitui os testes completos da CI. A validação foi executada em Linux; não
representa garantia de comportamento em outros sistemas.
