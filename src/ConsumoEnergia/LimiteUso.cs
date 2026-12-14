namespace ConsumoEnergia;

public sealed record RelatorioLimiteUso(
    string Aparelho, decimal LimiteMensal, decimal CustoAtual, decimal CustoSemAparelho,
    bool Viavel, int? MinutosDiariosMaximos, decimal? CustoComAjuste);

/// <summary>Calculates a local estimate; does not change scenario data or actual usage.</summary>
public static class LimiteUso
{
    public static RelatorioLimiteUso Calcular(Cenario cenario, string nome, decimal limiteMensal)
    {
        var atual = Estimador.Calcular(cenario);
        // Use the same budget bounds as the existing scenario report.
        AnaliseOrcamento.Analisar(atual, limiteMensal);
        if (string.IsNullOrWhiteSpace(nome) || nome.Length > 100)
            throw new ArgumentException("Nome do aparelho invalido.");
        var chave = IdentidadeAparelho.Chave(nome);
        var entrada = cenario.Aparelhos.SingleOrDefault(a =>
            IdentidadeAparelho.Comparador.Equals(IdentidadeAparelho.Chave(a.Nome), chave));
        if (entrada is null)
            throw new ArgumentException("Aparelho nao encontrado no cenario.");

        var item = atual.Aparelhos.Single(a =>
            IdentidadeAparelho.Comparador.Equals(IdentidadeAparelho.Chave(a.Nome), chave));
        var outros = atual.CustoTotal - item.Custo;
        if (outros > limiteMensal)
            return new(item.Nome, limiteMensal, atual.CustoTotal, outros, false, null, null);

        decimal Estimar(int minutos) => outros + Estimador.Calcular(
            new Cenario(cenario.TarifaPorKwh, [entrada with { HorasPorDia = minutos / 60m }])).CustoTotal;

        // Cost is nondecreasing in minutes, including cent-rounding plateaus.
        int fim = (int)decimal.Floor(entrada.HorasPorDia * 60m);
        if (fim > 0 && fim / 60m > entrada.HorasPorDia)
            fim--;
        int inicio = 0;
        while (inicio < fim)
        {
            int meio = inicio + (fim - inicio + 1) / 2;
            if (Estimar(meio) <= limiteMensal)
                inicio = meio;
            else
                fim = meio - 1;
        }

        return new(item.Nome, limiteMensal, atual.CustoTotal, outros, true, inicio, Estimar(inicio));
    }
}
