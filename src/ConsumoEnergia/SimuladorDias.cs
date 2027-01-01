namespace ConsumoEnergia;

public sealed record SimulacaoDias(
    string Aparelho, int DiasOriginais, int DiasSimulados, ComparacaoCenarios Comparacao);

public sealed record PontoSerieDias(int Dias, decimal TotalKwh, decimal CustoTotal);

/// <summary>Simulates days of usage during one billing period, without changing the original.</summary>
public static class SimuladorDias
{
    /// <summary>Estimates inclusive common usage-day alternatives independently.</summary>
    public static IReadOnlyList<PontoSerieDias> Serie(Cenario cenario, int inicio, int fim)
    {
        _ = Estimador.Calcular(cenario); // Reject invalid original days before substituting.
        if (inicio is < 1 or > 31 || fim is < 1 or > 31 || inicio > fim)
            throw new ArgumentException("Intervalo de dias simulados invalido.");
        var resultados = new List<PontoSerieDias>(fim - inicio + 1);
        for (int dias = inicio; dias <= fim; dias++)
        {
            var novo = cenario with
            {
                Aparelhos = cenario.Aparelhos.Select(a => a with { Dias = dias }).ToList()
            };
            // Re-estimate each point rather than scaling rounded costs.
            var relatorio = Estimador.Calcular(novo);
            resultados.Add(new PontoSerieDias(dias, relatorio.TotalKwh, relatorio.CustoTotal));
        }
        return resultados.AsReadOnly();
    }

    /// <summary>Applies a common hypothetical number of usage days to every appliance.</summary>
    public static ComparacaoCenarios SimularTodos(Cenario cenario, int dias)
    {
        var anterior = Estimador.Calcular(cenario);
        if (dias is < 1 or > 31)
            throw new ArgumentException("Dias simulados devem estar entre 1 e 31.");
        var novo = cenario with
        {
            Aparelhos = cenario.Aparelhos.Select(a => a with { Dias = dias }).ToList()
        };
        return ComparadorCenarios.CompararRelatorios(anterior, Estimador.Calcular(novo));
    }

    public static SimulacaoDias Simular(Cenario cenario, string nomeAparelho, int dias)
    {
        var anterior = Estimador.Calcular(cenario);
        if (dias is < 1 or > 31)
            throw new ArgumentException("Dias simulados devem estar entre 1 e 31.");
        if (!IdentidadeAparelho.NomeValido(nomeAparelho))
            throw new ArgumentException("Nome do aparelho invalido.");
        var chave = IdentidadeAparelho.Chave(nomeAparelho);
        bool Selecionado(Aparelho aparelho) =>
            IdentidadeAparelho.Comparador.Equals(IdentidadeAparelho.Chave(aparelho.Nome), chave);
        var original = cenario.Aparelhos.SingleOrDefault(Selecionado);
        if (original is null)
            throw new ArgumentException("Aparelho nao encontrado no cenario.");
        var novo = cenario with
        {
            Aparelhos = cenario.Aparelhos.Select(a => Selecionado(a) ? a with { Dias = dias } : a).ToList()
        };
        return new SimulacaoDias(original.Nome.Trim(), original.Dias, dias,
            ComparadorCenarios.CompararRelatorios(anterior, Estimador.Calcular(novo)));
    }
}
